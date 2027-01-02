"""8-Gate Prop-Firm Friendly Hard Risk Manager & 2-Tier Circuit Breaker."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from tradefx_bot.core.config import (
    DailyDDBasis,
    DDMode,
    RiskConfig,
    SizingMode,
    SymbolSessionRule,
)
from tradefx_bot.mt5.connector import MT5_MARGIN_MODE_RETAIL_HEDGING, SymbolSpec
from tradefx_bot.sessions.news_filter import HighImpactNewsFilter
from tradefx_bot.sessions.utc_and_session import DSTSessionFilter


class CircuitBreakerLevel(StrEnum):
    CLEAR = "CLEAR"
    DAILY_SOFT_PAUSE = "DAILY_SOFT_PAUSE"
    DAILY_HARD_CLOSE = "DAILY_HARD_CLOSE"
    OVERALL_HARD_CLOSE = "OVERALL_HARD_CLOSE"


@dataclass(frozen=True)
class PortfolioState:
    balance: float
    equity: float
    free_margin: float
    margin_used: float
    initial_balance: float
    high_water_mark: float
    daily_start_balance: float
    daily_start_equity: float
    floating_swap: float = 0.0
    estimated_open_exit_commission: float = 0.0
    open_positions_total: int = 0
    open_positions_for_symbol: int = 0
    open_positions_risk_amount: float = 0.0
    is_running: bool = True
    circuit_breaker_tripped: bool = False
    algo_trading_allowed: bool = True
    margin_mode: int = MT5_MARGIN_MODE_RETAIL_HEDGING

    @property
    def true_equity(self) -> float:
        """Equity net of open swap & estimated round-trip exit commission."""
        return self.equity + self.floating_swap - self.estimated_open_exit_commission


@dataclass(frozen=True)
class DrawdownMetrics:
    daily_basis_amount: float
    daily_dd_pct: float
    overall_basis_amount: float
    overall_dd_pct: float
    cb_level: CircuitBreakerLevel
    should_close_positions: bool


@dataclass(frozen=True)
class RiskDecision:
    approved: bool
    reason: str
    lot_size: float = 0.0
    estimated_risk_amount: float = 0.0
    required_margin: float = 0.0
    session_tag: str = ""
    drawdown: DrawdownMetrics | None = None


ProfitCalcFn = Callable[[str, str, float, float, float], float]
MarginCalcFn = Callable[[str, str, float, float], float]


def floor_to_step(value: float, step: float) -> float:
    if step <= 0:
        return value
    decimals = max(0, round(-math.log10(step)))
    steps = math.floor((value / step) + 1e-12)
    return round(steps * step, decimals)


class RiskManager:
    """Evaluates all 8 mandatory risk gates before any order is sent to MT5."""

    def __init__(
        self,
        config: RiskConfig,
        session_filter: DSTSessionFilter | None = None,
        news_filter: HighImpactNewsFilter | None = None,
    ) -> None:
        self.config = config
        self.session_filter = session_filter or DSTSessionFilter()
        self.news_filter = news_filter

    def evaluate_drawdown(self, portfolio: PortfolioState) -> DrawdownMetrics:
        true_eq = portfolio.true_equity

        if self.config.daily_dd_basis == DailyDDBasis.EQUITY:
            daily_basis = portfolio.daily_start_equity
        elif self.config.daily_dd_basis == DailyDDBasis.BALANCE:
            daily_basis = portfolio.daily_start_balance
        else:
            daily_basis = max(portfolio.daily_start_balance, portfolio.daily_start_equity)

        daily_loss = max(0.0, daily_basis - true_eq)
        daily_dd_pct = (daily_loss / daily_basis * 100.0) if daily_basis > 0 else 100.0

        overall_basis = (
            portfolio.high_water_mark
            if self.config.dd_mode == DDMode.TRAILING_HWM
            else portfolio.initial_balance
        )
        overall_loss = max(0.0, overall_basis - true_eq)
        overall_dd_pct = (overall_loss / overall_basis * 100.0) if overall_basis > 0 else 100.0

        if overall_dd_pct >= self.config.max_overall_dd_pct:
            return DrawdownMetrics(
                daily_basis_amount=daily_basis,
                daily_dd_pct=round(daily_dd_pct, 4),
                overall_basis_amount=overall_basis,
                overall_dd_pct=round(overall_dd_pct, 4),
                cb_level=CircuitBreakerLevel.OVERALL_HARD_CLOSE,
                should_close_positions=self.config.auto_close_on_overall_cb,
            )
        if daily_dd_pct >= self.config.daily_dd_hard_close_pct:
            return DrawdownMetrics(
                daily_basis_amount=daily_basis,
                daily_dd_pct=round(daily_dd_pct, 4),
                overall_basis_amount=overall_basis,
                overall_dd_pct=round(overall_dd_pct, 4),
                cb_level=CircuitBreakerLevel.DAILY_HARD_CLOSE,
                should_close_positions=self.config.auto_close_on_daily_cb,
            )
        if daily_dd_pct >= self.config.daily_dd_soft_pause_pct:
            return DrawdownMetrics(
                daily_basis_amount=daily_basis,
                daily_dd_pct=round(daily_dd_pct, 4),
                overall_basis_amount=overall_basis,
                overall_dd_pct=round(overall_dd_pct, 4),
                cb_level=CircuitBreakerLevel.DAILY_SOFT_PAUSE,
                should_close_positions=False,
            )

        return DrawdownMetrics(
            daily_basis_amount=daily_basis,
            daily_dd_pct=round(daily_dd_pct, 4),
            overall_basis_amount=overall_basis,
            overall_dd_pct=round(overall_dd_pct, 4),
            cb_level=CircuitBreakerLevel.CLEAR,
            should_close_positions=False,
        )

    def evaluate_entry(
        self,
        *,
        utc_now: datetime,
        side: str,
        entry_price: float,
        stop_loss: float,
        take_profit: float,
        symbol_spec: SymbolSpec,
        symbol_rule: SymbolSessionRule,
        portfolio: PortfolioState,
        profit_calc: ProfitCalcFn,
        margin_calc: MarginCalcFn,
    ) -> RiskDecision:
        dd = self.evaluate_drawdown(portfolio)

        # Gate 1: Bot, Preflight & Algo Guard
        if not portfolio.is_running:
            return RiskDecision(False, "BOT_PAUSED", drawdown=dd)
        if portfolio.circuit_breaker_tripped:
            return RiskDecision(False, "CB_ACTIVE", drawdown=dd)
        if portfolio.margin_mode != MT5_MARGIN_MODE_RETAIL_HEDGING:
            return RiskDecision(False, "NETTING_MODE_BLOCKED", drawdown=dd)
        if not portfolio.algo_trading_allowed:
            return RiskDecision(False, "ALGO_TRADING_DISABLED", drawdown=dd)

        # Gate 2: DST Session, Rollover Blackout & High-Impact USD News Filter
        sess = self.session_filter.evaluate(utc_now, symbol_rule)
        if not sess.allowed:
            return RiskDecision(False, sess.reason, session_tag=sess.session_tag, drawdown=dd)
        if self.news_filter is not None:
            news_dec = self.news_filter.evaluate(utc_now, symbol_rule.canonical_symbol)
            if news_dec.blocked:
                return RiskDecision(
                    False, news_dec.reason, session_tag=sess.session_tag, drawdown=dd
                )

        # Gate 3: Spread Guard
        if symbol_spec.spread_points > symbol_rule.max_spread_points:
            return RiskDecision(
                False,
                f"SPREAD_TOO_HIGH:{symbol_spec.spread_points}>{symbol_rule.max_spread_points}",
                session_tag=sess.session_tag,
                drawdown=dd,
            )

        # Gate 4 & Gate 5: 2-Tier Daily Loss & Overall Drawdown
        if dd.cb_level != CircuitBreakerLevel.CLEAR:
            return RiskDecision(
                False,
                f"DRAWDOWN_GUARD:{dd.cb_level.value}",
                session_tag=sess.session_tag,
                drawdown=dd,
            )

        # Gate 6: Max Concurrent Open Positions
        if portfolio.open_positions_total >= self.config.max_open_positions:
            return RiskDecision(
                False, "MAX_OPEN_POSITIONS_REACHED", session_tag=sess.session_tag, drawdown=dd
            )
        if portfolio.open_positions_for_symbol >= self.config.max_positions_per_symbol:
            return RiskDecision(
                False, "MAX_SYMBOL_POSITIONS_REACHED", session_tag=sess.session_tag, drawdown=dd
            )

        # Stops level & Bid/Ask directional sanity check (prevents MT5 10016 Invalid stops)
        min_stop_dist = symbol_spec.trade_stops_level * symbol_spec.point
        sl_dist = (entry_price - stop_loss) if side.upper() == "BUY" else (stop_loss - entry_price)
        tp_dist = (
            (take_profit - entry_price) if side.upper() == "BUY" else (entry_price - take_profit)
        )
        if sl_dist <= 0 or tp_dist <= 0:
            return RiskDecision(
                False, "INVALID_SL_TP_DIRECTION", session_tag=sess.session_tag, drawdown=dd
            )
        # MT5 validates BUY SL/TP against current BID, and SELL SL/TP against current ASK
        if side.upper() == "BUY":
            if (symbol_spec.bid - stop_loss) <= min_stop_dist or (take_profit - symbol_spec.bid) <= min_stop_dist:
                return RiskDecision(
                    False, "BELOW_BROKER_STOPS_LEVEL", session_tag=sess.session_tag, drawdown=dd
                )
        else:
            if (stop_loss - symbol_spec.ask) <= min_stop_dist or (symbol_spec.ask - take_profit) <= min_stop_dist:
                return RiskDecision(
                    False, "BELOW_BROKER_STOPS_LEVEL", session_tag=sess.session_tag, drawdown=dd
                )
        if sl_dist < min_stop_dist or tp_dist < min_stop_dist:
            return RiskDecision(
                False, "BELOW_BROKER_STOPS_LEVEL", session_tag=sess.session_tag, drawdown=dd
            )
        # Tiny floating-point rounding tolerance (0.005) prevents rejecting exact 1:2.0 rounded signals
        if (tp_dist / sl_dist) + 0.005 < self.config.min_rr_ratio:
            return RiskDecision(
                False,
                f"RR_BELOW_MIN:{tp_dist / sl_dist:.2f}<{self.config.min_rr_ratio:.2f}",
                session_tag=sess.session_tag,
                drawdown=dd,
            )

        # Gate 7: Dynamic Position Sizing (accurate to account currency + est commission)
        loss_per_1_lot = abs(
            profit_calc(side, symbol_spec.broker_symbol, 1.0, entry_price, stop_loss)
        ) + self.config.est_commission_per_lot
        if loss_per_1_lot <= 0:
            return RiskDecision(
                False, "INVALID_LOSS_PER_LOT", session_tag=sess.session_tag, drawdown=dd
            )

        if self.config.sizing_mode == SizingMode.FIXED_LOT:
            raw_lot = self.config.fixed_lot_size
            risk_budget = raw_lot * loss_per_1_lot
        else:
            risk_budget = portfolio.true_equity * (self.config.risk_per_trade_pct / 100.0)
            raw_lot = risk_budget / loss_per_1_lot

        lot = floor_to_step(raw_lot, symbol_spec.volume_step)
        if lot < symbol_spec.volume_min:
            return RiskDecision(
                False,
                f"LOT_BELOW_MIN:{lot:.4f}<{symbol_spec.volume_min:.4f}",
                session_tag=sess.session_tag,
                drawdown=dd,
            )
        lot = min(lot, symbol_spec.volume_max)
        actual_risk_amount = round(lot * loss_per_1_lot, 2)

        # Gate 7B: Cumulative Open Risk Cap (protects multi-position accounts within 5-7% max loss)
        daily_loss_so_far = max(0.0, dd.daily_basis_amount - portfolio.true_equity)
        projected_worst_loss = (
            daily_loss_so_far + max(0.0, portfolio.open_positions_risk_amount) + actual_risk_amount
        )
        projected_worst_pct = (
            (projected_worst_loss / dd.daily_basis_amount) * 100.0
            if dd.daily_basis_amount > 0
            else 100.0
        )
        if projected_worst_pct > self.config.max_total_open_risk_pct + 1e-6:
            return RiskDecision(
                False,
                f"TOTAL_OPEN_RISK_CAP:{projected_worst_pct:.2f}%>{self.config.max_total_open_risk_pct:.2f}%",
                session_tag=sess.session_tag,
                drawdown=dd,
            )

        # Gate 8: Free Margin & Margin Level Guard
        req_margin = margin_calc(side, symbol_spec.broker_symbol, lot, entry_price)
        if req_margin <= 0:
            return RiskDecision(
                False, "INVALID_MARGIN_CALC", session_tag=sess.session_tag, drawdown=dd
            )
        max_allowed_margin = portfolio.free_margin * (self.config.max_margin_usage_pct / 100.0)
        if req_margin > max_allowed_margin:
            return RiskDecision(
                False,
                f"INSUFFICIENT_MARGIN_GUARD:{req_margin:.2f}>{max_allowed_margin:.2f}",
                session_tag=sess.session_tag,
                drawdown=dd,
            )
        projected_total_margin = portfolio.margin_used + req_margin
        projected_margin_level = (
            (portfolio.true_equity / projected_total_margin) * 100.0
            if projected_total_margin > 0
            else 99999.0
        )
        if projected_margin_level < self.config.min_margin_level_pct:
            return RiskDecision(
                False,
                f"MARGIN_LEVEL_GUARD:{projected_margin_level:.1f}%<{self.config.min_margin_level_pct:.1f}%",
                session_tag=sess.session_tag,
                drawdown=dd,
            )

        return RiskDecision(
            approved=True,
            reason="APPROVED",
            lot_size=lot,
            estimated_risk_amount=actual_risk_amount,
            required_margin=round(req_margin, 2),
            session_tag=sess.session_tag,
            drawdown=dd,
        )
