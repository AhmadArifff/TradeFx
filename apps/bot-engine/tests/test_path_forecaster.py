"""Unit tests for Structural Path Forecaster & Historical KNN Pattern Matching."""

from __future__ import annotations

import numpy as np
import pandas as pd

from tradefx_bot.strategies.path_forecaster import (
    build_structural_path_forecast,
    match_historical_patterns,
)


def _make_df(bars: int = 300) -> pd.DataFrame:
    times = pd.date_range("2026-12-01", periods=bars, freq="15min", tz="UTC")
    rng = np.random.default_rng(7)
    closes = 47000.0 + np.cumsum(rng.normal(0.0, 55.0, size=bars))
    opens = np.concatenate(([47000.0], closes[:-1]))
    highs = np.maximum(opens, closes) + np.abs(rng.normal(25.0, 10.0, size=bars))
    lows = np.minimum(opens, closes) - np.abs(rng.normal(25.0, 10.0, size=bars))
    return pd.DataFrame({"time": times, "open": opens, "high": highs, "low": lows, "close": closes})


def test_match_historical_patterns_returns_valid_probabilities() -> None:
    df = _make_df(400)
    res = match_historical_patterns(df["close"].to_numpy(dtype=float))
    assert res["sample_count"] >= 5
    assert 0.0 <= res["avg_similarity_pct"] <= 100.0
    assert round(res["bull_prob_pct"] + res["bear_prob_pct"], 1) == 100.0


def test_build_structural_path_forecast_builds_strictly_ascending_future_times() -> None:
    df = _make_df(250)
    mid = float(df["close"].iloc[-1])
    plan = {
        "side": "SELL",
        "entry_price": mid + 250.0,
        "stop_loss": mid + 650.0,
        "take_profit": mid - 350.0,
        "rr_ratio": 1.5,
        "score": 85,
        "zone_label": "BEAR FVG (H1)",
    }
    fc = build_structural_path_forecast(
        canonical_symbol="BTCUSD",
        timeframe="M15",
        display_df=df,
        current_mid=mid,
        digits=2,
        htf_bias="BEAR",
        entry_plan=plan,
        nearest_bull_zone=None,
        nearest_bear_zone={"label": "BEAR FVG (H1)", "low": mid + 250.0, "high": mid + 450.0},
    )
    assert fc["primary_side"] == "SELL"
    assert 35.0 <= fc["primary_probability_pct"] <= 82.0
    assert round(fc["primary_probability_pct"] + fc["alt_probability_pct"], 1) == 100.0
    pts = fc["primary_path"]
    assert len(pts) == 4
    times = [p["time"] for p in pts]
    assert times == sorted(set(times))
    assert fc["projected_zone"]["low"] < fc["projected_zone"]["high"]
