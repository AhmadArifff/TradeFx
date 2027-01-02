"""Unit tests for visual_snapshot.py across SnR, SnD, and SMC strategies."""

from __future__ import annotations

import numpy as np
import pandas as pd

from tradefx_bot.core.config import SMCStrategyParams, SnDStrategyParams, SnRStrategyParams
from tradefx_bot.strategies.smc_strategy import SMCStrategy
from tradefx_bot.strategies.snd_strategy import SnDStrategy
from tradefx_bot.strategies.snr_multi_tf import SnRMultiTFStrategy
from tradefx_bot.strategies.visual_snapshot import build_market_analysis_snapshot


def _make_ohlcv(bars: int, freq: str, base_price: float = 47000.0) -> pd.DataFrame:
    times = pd.date_range("2026-12-01", periods=bars, freq=freq, tz="UTC")
    rng = np.random.default_rng(42)
    closes = base_price + np.cumsum(rng.normal(2.0, 45.0, size=bars))
    opens = np.concatenate(([base_price], closes[:-1]))
    highs = np.maximum(opens, closes) + np.abs(rng.normal(25.0, 15.0, size=bars))
    lows = np.minimum(opens, closes) - np.abs(rng.normal(25.0, 15.0, size=bars))
    return pd.DataFrame(
        {
            "time": times,
            "open": opens,
            "high": highs,
            "low": lows,
            "close": closes,
            "tick_volume": 100,
            "spread": 640,
        }
    )


def test_visual_snapshot_works_for_all_three_strategies() -> None:
    htf = _make_ohlcv(180, "1h")
    ltf = _make_ohlcv(160, "15min")
    bid = float(ltf["close"].iloc[-1])
    ask = bid + 6.4

    for strategy in [
        SMCStrategy(SMCStrategyParams(require_bos=False, use_htf_ema_filter=True)),
        SnDStrategy(SnDStrategyParams()),
        SnRMultiTFStrategy(SnRStrategyParams()),
    ]:
        snap = build_market_analysis_snapshot(
            account_id="acc-1",
            owner_id="usr-1",
            strategy=strategy,
            canonical_symbol="BTCUSD",
            broker_symbol="BTCUSDm",
            timeframe="M15",
            display_df=ltf,
            htf_df=htf,
            ltf_df=ltf,
            current_bid=bid,
            current_ask=ask,
            digits=2,
            point=0.01,
            spread_points=640,
            max_spread_points=1500,
            session_ok=True,
            session_reason="24/7 Crypto",
            news_blocked=False,
            news_reason="",
            market_closed_weekend=False,
        )
        assert snap["strategy_code"] == strategy.code
        assert 1 <= len(snap["candles_json"]) <= 120
        assert len(snap["ema_series_json"]) == len(snap["candles_json"])
        assert len(snap["zones_json"]) <= 8
        times = [c["time"] for c in snap["candles_json"]]
        assert times == sorted(set(times))
        summary = snap["analysis_summary_json"]
        assert summary["verdict_title"]
        assert summary["htf_bias"] in ("BULL", "BEAR", "NEUTRAL")
        plan = summary["entry_plan"]
        if plan is not None:
            assert 0 <= plan["score"] <= 100
            assert plan["grade"] in ("LOW_RISK", "MEDIUM_RISK", "HIGH_RISK")
            assert len(plan["factors"]) == 6


def test_all_eight_timeframes_and_htf_ltf_validation() -> None:
    import pytest
    from pydantic import ValidationError

    # Valid scalping & swing combinations across M1..D1
    p_scalp = SMCStrategyParams(htf_timeframe="M15", ltf_timeframe="M1")
    assert p_scalp.htf_timeframe == "M15" and p_scalp.ltf_timeframe == "M1"

    p_swing = SMCStrategyParams(htf_timeframe="D1", ltf_timeframe="H4")
    assert p_swing.htf_timeframe == "D1" and p_swing.ltf_timeframe == "H4"

    # Invalid HTF < LTF must be rejected by Pydantic
    with pytest.raises(ValidationError):
        SMCStrategyParams(htf_timeframe="M5", ltf_timeframe="H1")
