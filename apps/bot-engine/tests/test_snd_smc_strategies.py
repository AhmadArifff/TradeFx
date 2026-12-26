"""Unit tests for SnDStrategy, SMCStrategy (anti-repainting & Bid/Ask), and EventBacktester Auto-BE."""

import numpy as np
import pandas as pd

from tradefx_bot.backtest.event_backtester import EventBacktester
from tradefx_bot.core.config import (
    RiskConfig,
    SMCStrategyParams,
    SnDStrategyParams,
    SymbolSessionRule,
)
from tradefx_bot.strategies.base import BaseStrategy, SignalAction, TradeSignal
from tradefx_bot.strategies.smc_strategy import SMCStrategy
from tradefx_bot.strategies.snd_strategy import SnDStrategy


def _synthetic_bull_impulse_htf() -> pd.DataFrame:
    times = pd.date_range("2026-10-01 00:00:00", periods=45, freq="1h", tz="UTC")
    opens = np.full(45, 2600.0)
    highs = np.full(45, 2604.0)
    lows = np.full(45, 2596.0)
    closes = np.full(45, 2601.0)

    # Bar 29: small base candle
    opens[29], highs[29], lows[29], closes[29] = 2600.0, 2602.0, 2598.0, 2600.5
    # Bar 30: strong bullish impulse departure (creates Demand zone & Bullish FVG with bar 31!)
    opens[30], highs[30], lows[30], closes[30] = 2600.5, 2625.0, 2600.0, 2624.0
    # Bar 31: keeps gap open above bar 29 high (2602.0) -> Bullish FVG [2602, 2618]
    opens[31], highs[31], lows[31], closes[31] = 2624.0, 2630.0, 2618.0, 2628.0
    # Remaining bars hold high so zone stays valid
    for i in range(32, 45):
        opens[i], highs[i], lows[i], closes[i] = 2626.0, 2632.0, 2620.0, 2627.0

    return pd.DataFrame({"time": times, "open": opens, "high": highs, "low": lows, "close": closes})


def test_snd_demand_zone_not_visible_before_impulse_bar_closes() -> None:
    htf = _synthetic_bull_impulse_htf()
    strat = SnDStrategy(SnDStrategyParams(base_body_max_atr_mult=0.7, impulse_body_atr_mult=1.2))

    before_close = htf["time"].iloc[30] + pd.Timedelta(minutes=30)
    after_close = htf["time"].iloc[30] + pd.Timedelta(hours=1)

    assert len([z for z in strat.build_confirmed_zones(htf, before_close) if z.kind == "DEMAND"]) == 0
    assert len([z for z in strat.build_confirmed_zones(htf, after_close) if z.kind == "DEMAND"]) >= 1


def test_smc_bull_fvg_not_visible_before_third_candle_closes() -> None:
    htf = _synthetic_bull_impulse_htf()
    strat = SMCStrategy(SMCStrategyParams(fvg_min_gap_atr_mult=0.25))

    before_close = htf["time"].iloc[31] + pd.Timedelta(minutes=45)
    after_close = htf["time"].iloc[31] + pd.Timedelta(hours=1)

    assert len([z for z in strat.build_confirmed_fvgs(htf, before_close) if z.kind == "BULL_FVG"]) == 0
    fvgs_after = [z for z in strat.build_confirmed_fvgs(htf, after_close) if z.kind == "BULL_FVG"]
    assert len(fvgs_after) >= 1
    assert fvgs_after[0].low == 2602.0
    assert fvgs_after[0].high == 2618.0


def test_event_backtester_auto_breakeven_triggers_be_hit_conservatively() -> None:
    class _OneShotBuyStrategy(BaseStrategy):
        code = "TEST_ONE_SHOT"

        def __init__(self) -> None:
            self.fired = False

        def evaluate(self, *, canonical_symbol, htf_df, ltf_df, current_bid, current_ask, used_zone_counts=None, bars_since_last_sl=None):
            if self.fired:
                return TradeSignal(SignalAction.HOLD, canonical_symbol)
            self.fired = True
            return TradeSignal(
                action=SignalAction.BUY,
                canonical_symbol=canonical_symbol,
                entry_price=current_ask,
                stop_loss=current_ask - 10.0,
                take_profit=current_ask + 25.0,
                zone_id="Z1",
                reason="TEST",
            )

    htf_times = pd.date_range("2026-10-01 00:00:00", periods=80, freq="1h", tz="UTC")
    htf_df = pd.DataFrame({
        "time": htf_times,
        "open": np.full(80, 2600.0),
        "high": np.full(80, 2605.0),
        "low": np.full(80, 2595.0),
        "close": np.full(80, 2600.0),
    })

    ltf_times = pd.date_range("2026-10-03 00:00:00", periods=80, freq="15min", tz="UTC")
    opens = np.full(80, 2600.0)
    highs = np.full(80, 2602.0)
    lows = np.full(80, 2598.0)
    closes = np.full(80, 2600.0)
    # Bar 61 rallies +12 (above +10 = 1.0R) to trigger BE for subsequent bars
    highs[61] = 2615.0
    closes[61] = 2612.0
    # Bar 62 pulls back through entry price (2600.1) -> should close as BE_HIT instead of SL_HIT
    lows[62] = 2598.0
    closes[62] = 2599.0

    ltf_df = pd.DataFrame({
        "time": ltf_times,
        "open": opens,
        "high": highs,
        "low": lows,
        "close": closes,
        "spread": 100,
    })

    bt = EventBacktester(
        strategy=_OneShotBuyStrategy(),
        risk_config=RiskConfig(risk_per_trade_pct=0.5, min_rr_ratio=2.0),
        symbol_rule=SymbolSessionRule(
            canonical_symbol="XAUUSD",
            broker_symbol="XAUUSDm",
            max_spread_points=500,
            max_deviation_points=300,
            trade_24_7=True,
            allow_weekend=True,
        ),
        point=0.001,
        contract_size=100.0,
        leverage=100,
        slippage_points=0,
        auto_be_rr=1.0,
    )
    report = bt.run(htf_df=htf_df, ltf_df=ltf_df, initial_balance=10_000.0)
    assert report.total_trades == 1
    assert report.trades[0].close_reason == "BE_HIT"
    assert abs(report.trades[0].net_profit) < 1.0
