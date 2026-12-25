"""Tests for SnRMultiTFStrategy: Anti-Repainting, Cooldown, Zero-Range Guard."""

import numpy as np
import pandas as pd

from tradefx_bot.core.config import SnRStrategyParams
from tradefx_bot.strategies.base import SignalAction
from tradefx_bot.strategies.snr_multi_tf import SnRMultiTFStrategy


def _synthetic_htf_with_double_bottom() -> pd.DataFrame:
    times = pd.date_range("2026-11-01 00:00:00", periods=60, freq="1h", tz="UTC")
    base = np.full(60, 2650.0)
    # Create two clean swing lows near 2630 at indices 20 and 38
    for center in (20, 38):
        base[center - 3 : center + 4] = [2646, 2640, 2635, 2630, 2636, 2642, 2648]
    # Keep price trending gently up after 42
    base[45:] = np.linspace(2650, 2662, 15)

    return pd.DataFrame(
        {
            "time": times,
            "open": base,
            "high": base + 3.0,
            "low": base - 3.0,
            "close": base + 1.0,
        }
    )


def test_anti_repaint_fractal_not_visible_before_confirmation_bar() -> None:
    htf = _synthetic_htf_with_double_bottom()
    strat = SnRMultiTFStrategy(SnRStrategyParams(fractal_period=3, min_zone_touches=2))

    # Swing #2 at index 38 requires bar 38+3=41 to close (close_time = time[41] + 1h)
    before_confirm = htf["time"].iloc[41] + pd.Timedelta(minutes=30)
    after_confirm = htf["time"].iloc[41] + pd.Timedelta(hours=1)

    zones_before = strat.build_confirmed_zones(htf, as_of_utc=before_confirm)
    zones_after = strat.build_confirmed_zones(htf, as_of_utc=after_confirm)

    assert len([z for z in zones_before if z.kind == "SUPPORT"]) == 0
    assert len([z for z in zones_after if z.kind == "SUPPORT"]) >= 1


def test_cooldown_and_zero_range_candle_blocked() -> None:
    htf = _synthetic_htf_with_double_bottom()
    ltf_times = pd.date_range("2026-11-03 00:00:00", periods=30, freq="15min", tz="UTC")
    ltf = pd.DataFrame(
        {
            "time": ltf_times,
            "open": np.full(30, 2632.0),
            "high": np.full(30, 2634.0),
            "low": np.full(30, 2630.0),
            "close": np.full(30, 2633.0),
        }
    )
    strat = SnRMultiTFStrategy(SnRStrategyParams(cooldown_bars_after_sl=4, use_htf_ema_filter=False))

    # Blocked by post-SL cooldown
    sig_cd = strat.evaluate(
        canonical_symbol="XAUUSD",
        htf_df=htf,
        ltf_df=ltf,
        current_bid=2633.0,
        current_ask=2633.2,
        bars_since_last_sl=2,
    )
    assert sig_cd.action == SignalAction.HOLD
    assert sig_cd.reason == "COOLDOWN_AFTER_SL"

    # Zero-range last candle blocked
    ltf.loc[29, ["open", "high", "low", "close"]] = 2633.0
    sig_zero = strat.evaluate(
        canonical_symbol="XAUUSD",
        htf_df=htf,
        ltf_df=ltf,
        current_bid=2633.0,
        current_ask=2633.2,
        bars_since_last_sl=None,
    )
    assert sig_zero.action == SignalAction.HOLD
    assert sig_zero.reason == "WEAK_OR_ZERO_CANDLE"
