"""Shared NumPy-fast helpers for pure, anti-repainting trading strategies."""

from __future__ import annotations

import numpy as np
import pandas as pd


def compute_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    prev_close = df["close"].shift(1)
    tr = pd.concat(
        [
            df["high"] - df["low"],
            (df["high"] - prev_close).abs(),
            (df["low"] - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return tr.rolling(window=period, min_periods=period).mean()


def series_to_utc_ns(series: pd.Series) -> np.ndarray:
    ts = pd.to_datetime(series, utc=True).dt.as_unit("ns")
    return ts.astype("int64").to_numpy(dtype=np.int64)


def infer_bar_dur_ns(times_ns: np.ndarray, default_minutes: int = 60) -> int:
    if len(times_ns) < 2:
        return default_minutes * 60 * 1_000_000_000
    diffs = np.diff(times_ns)
    pos = diffs[diffs > 0]
    if len(pos) == 0:
        return default_minutes * 60 * 1_000_000_000
    return int(np.median(pos))


def is_bullish_confirmation(
    po: float, pc: float, o: float, h: float, low: float, c: float, *, allow_momentum: bool = False
) -> tuple[bool, str]:
    candle_range = h - low
    if candle_range <= 0:
        return False, ""
    lower_wick = min(o, c) - low
    if lower_wick >= 0.50 * candle_range and c >= (low + 0.50 * candle_range):
        return True, "BULLISH_PIN_BAR"
    if pc < po and c > o and c >= po and o <= pc:
        return True, "BULLISH_ENGULFING"
    if allow_momentum and c > o and (c - o) >= 0.55 * candle_range:
        return True, "BULLISH_CLOSE"
    return False, ""


def is_bearish_confirmation(
    po: float, pc: float, o: float, h: float, low: float, c: float, *, allow_momentum: bool = False
) -> tuple[bool, str]:
    candle_range = h - low
    if candle_range <= 0:
        return False, ""
    upper_wick = h - max(o, c)
    if upper_wick >= 0.50 * candle_range and c <= (h - 0.50 * candle_range):
        return True, "BEARISH_PIN_BAR"
    if pc > po and c < o and c <= po and o >= pc:
        return True, "BEARISH_ENGULFING"
    if allow_momentum and c < o and (o - c) >= 0.55 * candle_range:
        return True, "BEARISH_CLOSE"
    return False, ""
