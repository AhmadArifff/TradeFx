"""Tests for Barakah 50/50 HWM Profit-Sharing Calculator & EventBacktester BTCUSD."""

import numpy as np
import pandas as pd

from tradefx_bot.backtest.event_backtester import EventBacktester
from tradefx_bot.core.config import RiskConfig, SnRStrategyParams, SymbolSessionRule
from tradefx_bot.journal.barakah_profit_sharing import BarakahProfitSharingCalculator
from tradefx_bot.strategies.snr_multi_tf import SnRMultiTFStrategy


def test_barakah_hwm_net_profit_covers_drawdown_before_50_50_split() -> None:
    calc = BarakahProfitSharingCalculator()

    # Week 1: Loss -$100 -> 0 allocation, HWM remains 0
    w1 = calc.settle_period(
        period_label="2026-W50",
        period_net_profit=-100.0,
        previous_cumulative_profit=0.0,
        hwm_before=0.0,
        currency="USD",
    )
    assert w1.allocatable_profit == 0.0
    assert w1.charity_share_amount == 0.0
    assert w1.hwm_after == 0.0

    # Week 2: Profit +$300 -> Cumulative +$200 -> Allocatable = $200 (NOT $300!)
    w2 = calc.settle_period(
        period_label="2026-W51",
        period_net_profit=300.0,
        previous_cumulative_profit=w1.cumulative_net_profit,
        hwm_before=w1.hwm_after,
        currency="USD",
        swap_detected_count=1,
    )
    assert w2.allocatable_profit == 200.0
    assert w2.owner_share_amount == 100.0
    assert w2.charity_share_amount == 100.0
    assert w2.hwm_after == 200.0
    assert w2.swap_warning is not None

    # Verify exact 5 QS. Al-Baqarah: 215 buckets sum to $100.00
    by_code = {b.code: b.amount for b in w2.buckets}
    assert by_code == {
        "PARENTS_KIN": 25.0,
        "POOR_WIDOWS": 30.0,
        "ORPHANS_EDU": 25.0,
        "JARIYAH_WAQF": 15.0,
        "EMERGENCY_TRAVELER": 5.0,
    }
    assert round(sum(by_code.values()), 2) == 100.0


def test_event_backtester_handles_high_priced_btcusd_cleanly() -> None:
    htf_times = pd.date_range("2026-10-01 00:00:00", periods=100, freq="1h", tz="UTC")
    ltf_times = pd.date_range("2026-10-01 00:00:00", periods=400, freq="15min", tz="UTC")
    htf_prices = 92_000.0 + np.sin(np.linspace(0, 8 * np.pi, 100)) * 500.0
    ltf_prices = 92_000.0 + np.sin(np.linspace(0, 8 * np.pi, 400)) * 500.0

    htf_df = pd.DataFrame(
        {
            "time": htf_times,
            "open": htf_prices,
            "high": htf_prices + 150.0,
            "low": htf_prices - 150.0,
            "close": htf_prices + 20.0,
            "spread": 80,
        }
    )
    ltf_df = pd.DataFrame(
        {
            "time": ltf_times,
            "open": ltf_prices,
            "high": ltf_prices + 120.0,
            "low": ltf_prices - 120.0,
            "close": ltf_prices + 10.0,
            "spread": 80,
        }
    )

    bt = EventBacktester(
        strategy=SnRMultiTFStrategy(SnRStrategyParams(use_htf_ema_filter=False)),
        risk_config=RiskConfig(risk_per_trade_pct=0.5),
        symbol_rule=SymbolSessionRule(
            canonical_symbol="BTCUSD",
            broker_symbol="BTCUSDm",
            max_spread_points=500,
            max_deviation_points=300,
            trade_24_7=True,
            allow_weekend=True,
        ),
        point=0.01,
        contract_size=1.0,
        leverage=20,
    )
    report = bt.run(htf_df=htf_df, ltf_df=ltf_df, initial_balance=10_000.0)
    assert report.canonical_symbol == "BTCUSD"
    assert report.final_balance > 0
    assert report.barakah_summary is not None
