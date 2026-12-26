"""Custom Event-Driven Pandas Backtester with Bid/Ask spread, commission, slippage & HWM Barakah."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from tradefx_bot.core.config import (
    ProfitSharingConfig,
    RiskConfig,
    SymbolSessionRule,
)
from tradefx_bot.journal.barakah_profit_sharing import (
    BarakahPeriodReport,
    BarakahProfitSharingCalculator,
)
from tradefx_bot.mt5.connector import MT5_ORDER_FILLING_IOC, SymbolSpec
from tradefx_bot.risk.risk_manager import PortfolioState, RiskManager
from tradefx_bot.sessions.utc_and_session import DSTSessionFilter
from tradefx_bot.strategies.base import BaseStrategy, SignalAction
from tradefx_bot.strategies.snr_multi_tf import compute_atr


@dataclass(frozen=True)
class BacktestTrade:
    side: str
    entry_time: pd.Timestamp
    exit_time: pd.Timestamp
    entry_price: float
    exit_price: float
    stop_loss: float
    take_profit: float
    volume: float
    net_profit: float
    close_reason: str
    session_tag: str
    zone_id: str


@dataclass
class BacktestReport:
    canonical_symbol: str
    strategy_code: str
    initial_balance: float
    final_balance: float
    net_return_pct: float
    total_trades: int
    wins: int
    losses: int
    win_rate_pct: float
    profit_factor: float
    max_drawdown_pct: float
    expectancy: float
    trades: list[BacktestTrade] = field(default_factory=list)
    barakah_summary: BarakahPeriodReport | None = None


class EventBacktester:
    """Runs the exact same BaseStrategy & 8-Gate RiskManager on True-UTC OHLCV bars."""

    def __init__(
        self,
        *,
        strategy: BaseStrategy,
        risk_config: RiskConfig,
        symbol_rule: SymbolSessionRule,
        point: float,
        contract_size: float,
        leverage: int = 100,
        volume_min: float = 0.01,
        volume_max: float = 100.0,
        volume_step: float = 0.01,
        slippage_points: int = 2,
        auto_be_rr: float | None = None,
        profit_sharing_config: ProfitSharingConfig | None = None,
    ) -> None:
        self.strategy = strategy
        self.risk_config = risk_config
        self.risk_manager = RiskManager(risk_config, DSTSessionFilter())
        self.symbol_rule = symbol_rule
        self.point = point
        self.contract_size = contract_size
        self.leverage = leverage
        self.volume_min = volume_min
        self.volume_max = volume_max
        self.volume_step = volume_step
        self.slippage_points = slippage_points
        self.auto_be_rr = auto_be_rr
        self.barakah_calc = BarakahProfitSharingCalculator(profit_sharing_config)

    def _sim_profit(
        self, side: str, _broker_symbol: str, volume: float, open_price: float, close_price: float
    ) -> float:
        delta = (close_price - open_price) if side.upper() == "BUY" else (open_price - close_price)
        return delta * volume * self.contract_size

    def _sim_margin(self, _side: str, _broker_symbol: str, volume: float, price: float) -> float:
        notional = volume * self.contract_size * price
        return notional / max(1, self.leverage)

    def run(
        self,
        *,
        htf_df: pd.DataFrame,
        ltf_df: pd.DataFrame,
        initial_balance: float = 10_000.0,
        currency: str = "USD",
    ) -> BacktestReport:
        htf = htf_df.copy()
        ltf = ltf_df.copy()
        htf["time"] = pd.to_datetime(htf["time"], utc=True)
        ltf["time"] = pd.to_datetime(ltf["time"], utc=True)
        htf = htf.sort_values("time").reset_index(drop=True)
        ltf = ltf.sort_values("time").reset_index(drop=True)

        balance = initial_balance
        hwm = initial_balance
        peak_equity = initial_balance
        max_dd_pct = 0.0

        current_day: pd.Timestamp | None = None
        daily_start_balance = initial_balance
        daily_start_equity = initial_balance
        daily_cb_tripped = False

        open_pos: dict | None = None
        trades: list[BacktestTrade] = []
        used_zone_counts: dict[str, int] = {}
        bars_since_last_sl: int | None = None

        warmup = max(60, getattr(self.strategy, "params", None).htf_ema_period if hasattr(self.strategy, "params") else 60)

        # Precompute NumPy int64 nanoseconds explicitly (safe across Pandas 2.x and 3.x)
        ltf_times_ns = ltf["time"].dt.as_unit("ns").astype("int64").to_numpy(dtype=np.int64)
        htf_times_ns = htf["time"].dt.as_unit("ns").astype("int64").to_numpy(dtype=np.int64)
        ltf_lows = ltf["low"].to_numpy(dtype=float)
        ltf_highs = ltf["high"].to_numpy(dtype=float)
        ltf_closes = ltf["close"].to_numpy(dtype=float)
        ltf_spreads = (
            ltf["spread"].fillna(20).to_numpy(dtype=int)
            if "spread" in ltf.columns
            else np.full(len(ltf), 20, dtype=int)
        )
        ltf_atr_arr = compute_atr(ltf, 14).to_numpy(dtype=float)

        for idx in range(warmup, len(ltf)):
            bar_ns = int(ltf_times_ns[idx])
            bar_time = pd.Timestamp(bar_ns, tz="UTC")
            bar_day = bar_time.normalize()
            if current_day is None or bar_day > current_day:
                current_day = bar_day
                daily_start_balance = balance
                daily_start_equity = balance
                daily_cb_tripped = False

            spread_pts = int(ltf_spreads[idx])
            spread_px = spread_pts * self.point
            slip_px = self.slippage_points * self.point

            # 1) Manage existing open position on current bar (conservative: SL checked before TP)
            if open_pos is not None:
                bar_low = float(ltf_lows[idx])
                bar_high = float(ltf_highs[idx])
                hit_reason = None
                exit_price = 0.0

                if open_pos["side"] == "BUY":
                    if bar_low <= open_pos["sl"]:
                        hit_reason = "BE_HIT" if open_pos.get("be_active") else "SL_HIT"
                        exit_price = open_pos["sl"] - slip_px
                    elif bar_high >= open_pos["tp"]:
                        hit_reason = "TP_HIT"
                        exit_price = open_pos["tp"]
                    elif (
                        self.auto_be_rr is not None
                        and not open_pos.get("be_active")
                        and bar_high >= open_pos["entry_price"] + open_pos["initial_risk"] * self.auto_be_rr
                    ):
                        # Conservative: move SL to BE for subsequent bars only (no intra-bar look-ahead)
                        open_pos["sl"] = open_pos["entry_price"]
                        open_pos["be_active"] = True
                else:
                    ask_high = bar_high + spread_px
                    ask_low = bar_low + spread_px
                    if ask_high >= open_pos["sl"]:
                        hit_reason = "BE_HIT" if open_pos.get("be_active") else "SL_HIT"
                        exit_price = open_pos["sl"] + slip_px
                    elif ask_low <= open_pos["tp"]:
                        hit_reason = "TP_HIT"
                        exit_price = open_pos["tp"]
                    elif (
                        self.auto_be_rr is not None
                        and not open_pos.get("be_active")
                        and ask_low <= open_pos["entry_price"] - open_pos["initial_risk"] * self.auto_be_rr
                    ):
                        open_pos["sl"] = open_pos["entry_price"]
                        open_pos["be_active"] = True

                if hit_reason is not None:
                    gross = self._sim_profit(
                        open_pos["side"],
                        self.symbol_rule.broker_symbol,
                        open_pos["volume"],
                        open_pos["entry_price"],
                        exit_price,
                    )
                    comm = open_pos["volume"] * self.risk_config.est_commission_per_lot
                    net_pnl = round(gross - comm, 2)
                    balance = round(balance + net_pnl, 2)
                    hwm = max(hwm, balance)
                    peak_equity = max(peak_equity, balance)
                    dd_now = ((peak_equity - balance) / peak_equity * 100.0) if peak_equity > 0 else 0.0
                    max_dd_pct = max(max_dd_pct, dd_now)

                    trades.append(
                        BacktestTrade(
                            side=open_pos["side"],
                            entry_time=open_pos["entry_time"],
                            exit_time=bar_time,
                            entry_price=open_pos["entry_price"],
                            exit_price=round(exit_price, 5),
                            stop_loss=open_pos["sl"],
                            take_profit=open_pos["tp"],
                            volume=open_pos["volume"],
                            net_profit=net_pnl,
                            close_reason=hit_reason,
                            session_tag=open_pos["session_tag"],
                            zone_id=open_pos["zone_id"],
                        )
                    )
                    bars_since_last_sl = 0 if hit_reason == "SL_HIT" else None
                    open_pos = None
                    continue

            if bars_since_last_sl is not None:
                bars_since_last_sl += 1

            # 2) If flat, skip fast if spread exceeds cap or outside session before invoking strategy
            if open_pos is not None:
                continue
            if spread_pts > self.symbol_rule.max_spread_points:
                continue

            cur_bid = float(ltf_closes[idx])
            cur_ask = cur_bid + spread_px

            htf_end = int(np.searchsorted(htf_times_ns, bar_ns, side="right"))
            if htf_end < 30:
                continue
            htf_start = max(0, htf_end - 160)
            htf_slice = htf.iloc[htf_start:htf_end]
            ltf_slice = ltf.iloc[max(0, idx - 30) : idx + 1]

            eval_kwargs: dict = {
                "canonical_symbol": self.symbol_rule.canonical_symbol,
                "htf_df": htf_slice,
                "ltf_df": ltf_slice,
                "current_bid": cur_bid,
                "current_ask": cur_ask,
                "used_zone_counts": used_zone_counts,
                "bars_since_last_sl": bars_since_last_sl,
            }
            if hasattr(self.strategy, "supports_precomputed_atr") or hasattr(self.strategy, "_htf_cache_key"):
                eval_kwargs["precomputed_ltf_atr"] = float(ltf_atr_arr[idx])

            signal = self.strategy.evaluate(**eval_kwargs)
            if signal.action == SignalAction.HOLD:
                continue

            # Match live MT5: validate RR/stops/lot at quoted pre-slippage price, then simulate fill slippage
            quoted_entry = cur_ask if signal.action == SignalAction.BUY else cur_bid
            fill_entry = (cur_ask + slip_px) if signal.action == SignalAction.BUY else (cur_bid - slip_px)
            spec = SymbolSpec(
                canonical_symbol=self.symbol_rule.canonical_symbol,
                broker_symbol=self.symbol_rule.broker_symbol,
                digits=2,
                point=self.point,
                spread_points=spread_pts,
                bid=cur_bid,
                ask=cur_ask,
                volume_min=self.volume_min,
                volume_max=self.volume_max,
                volume_step=self.volume_step,
                trade_stops_level=0,
                trade_freeze_level=0,
                filling_mode=MT5_ORDER_FILLING_IOC,
                filling_mode_name="IOC",
                contract_size=self.contract_size,
                swap_mode=0,
                swap_long=0.0,
                swap_short=0.0,
            )
            portfolio = PortfolioState(
                balance=balance,
                equity=balance,
                free_margin=balance,
                margin_used=0.0,
                initial_balance=initial_balance,
                high_water_mark=hwm,
                daily_start_balance=daily_start_balance,
                daily_start_equity=daily_start_equity,
                open_positions_total=0,
                open_positions_for_symbol=0,
                is_running=not daily_cb_tripped,
                circuit_breaker_tripped=daily_cb_tripped,
            )
            decision = self.risk_manager.evaluate_entry(
                utc_now=bar_time.to_pydatetime(),
                side=signal.action.value,
                entry_price=quoted_entry,
                stop_loss=signal.stop_loss,
                take_profit=signal.take_profit,
                symbol_spec=spec,
                symbol_rule=self.symbol_rule,
                portfolio=portfolio,
                profit_calc=self._sim_profit,
                margin_calc=self._sim_margin,
            )
            if decision.drawdown and decision.drawdown.cb_level.value != "CLEAR":
                daily_cb_tripped = True
            if not decision.approved:
                continue

            open_pos = {
                "side": signal.action.value,
                "entry_time": bar_time,
                "entry_price": round(fill_entry, 5),
                "sl": signal.stop_loss,
                "tp": signal.take_profit,
                "initial_risk": abs(fill_entry - signal.stop_loss),
                "be_active": False,
                "volume": decision.lot_size,
                "session_tag": decision.session_tag,
                "zone_id": signal.zone_id,
            }
            if signal.zone_id:
                used_zone_counts[signal.zone_id] = used_zone_counts.get(signal.zone_id, 0) + 1

        # Compute summary metrics
        total_trades = len(trades)
        wins = sum(1 for t in trades if t.net_profit > 0)
        losses = sum(1 for t in trades if t.net_profit <= 0)
        gross_profit = sum(t.net_profit for t in trades if t.net_profit > 0)
        gross_loss = abs(sum(t.net_profit for t in trades if t.net_profit < 0))
        profit_factor = round(gross_profit / gross_loss, 2) if gross_loss > 0 else (99.0 if gross_profit > 0 else 0.0)
        win_rate_pct = round((wins / total_trades * 100.0), 2) if total_trades > 0 else 0.0
        net_profit_total = round(balance - initial_balance, 2)
        net_return_pct = round((net_profit_total / initial_balance * 100.0), 2) if initial_balance > 0 else 0.0
        expectancy = round(net_profit_total / total_trades, 2) if total_trades > 0 else 0.0

        barakah = self.barakah_calc.settle_period(
            period_label="BACKTEST_TOTAL",
            period_net_profit=net_profit_total,
            previous_cumulative_profit=0.0,
            hwm_before=0.0,
            currency=currency,
            swap_detected_count=0,
        )

        return BacktestReport(
            canonical_symbol=self.symbol_rule.canonical_symbol,
            strategy_code=self.strategy.code,
            initial_balance=initial_balance,
            final_balance=balance,
            net_return_pct=net_return_pct,
            total_trades=total_trades,
            wins=wins,
            losses=losses,
            win_rate_pct=win_rate_pct,
            profit_factor=profit_factor,
            max_drawdown_pct=round(max_dd_pct, 2),
            expectancy=expectancy,
            trades=trades,
            barakah_summary=barakah,
        )
