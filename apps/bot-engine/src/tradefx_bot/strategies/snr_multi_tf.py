"""Multi-Timeframe Support & Resistance Strategy (Anti-Repaint, Bid/Ask Aware, Cooldown Guard)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np
import pandas as pd

from tradefx_bot.core.config import SnRStrategyParams
from tradefx_bot.strategies.base import BaseStrategy, SignalAction, TradeSignal


@dataclass
class SnRZone:
    zone_id: str
    kind: Literal["SUPPORT", "RESISTANCE"]
    level: float
    low: float
    high: float
    touches: int
    confirmed_at: pd.Timestamp
    broken: bool = False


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


def _infer_bar_duration(df: pd.DataFrame) -> pd.Timedelta:
    if len(df) < 2:
        return pd.Timedelta(hours=1)
    diffs = df["time"].diff().dropna()
    median = diffs.median()
    return median if pd.notna(median) and median > pd.Timedelta(0) else pd.Timedelta(hours=1)


class SnRMultiTFStrategy(BaseStrategy):
    """Detects HTF (H1/H4) confirmed SnR zones and triggers entries on closed LTF (M15) bars."""

    code = "SNR_MULTI_TF_V1"

    def __init__(self, params: SnRStrategyParams | None = None) -> None:
        self.params = params or SnRStrategyParams()
        self._htf_cache_key: tuple | None = None
        self._htf_cache_bias: Literal["BULL", "BEAR", "NEUTRAL"] = "NEUTRAL"
        self._htf_cache_zones: list[SnRZone] = []

    def build_confirmed_zones(
        self, htf_df: pd.DataFrame, as_of_utc: pd.Timestamp
    ) -> list[SnRZone]:
        """Builds HTF SnR zones using strictly confirmed fractals (no look-ahead bias)."""
        n = self.params.fractal_period
        if len(htf_df) < max(2 * n + 1, 20):
            return []

        df = htf_df.reset_index(drop=True)
        bar_dur = _infer_bar_duration(df)
        atr_series = compute_atr(df, 14)
        highs = df["high"].to_numpy(dtype=float)
        lows = df["low"].to_numpy(dtype=float)
        closes = df["close"].to_numpy(dtype=float)
        times = pd.to_datetime(df["time"], utc=True)

        # Collect confirmed swing points whose confirmation bar (i + n) closed at or before as_of_utc
        raw_swings: list[tuple[Literal["SUPPORT", "RESISTANCE"], float, float, pd.Timestamp]] = []
        for i in range(n, len(df) - n):
            confirm_close_time = times.iloc[i + n] + bar_dur
            if confirm_close_time > as_of_utc:
                break
            atr_val = float(atr_series.iloc[i]) if pd.notna(atr_series.iloc[i]) else 0.0
            if atr_val <= 0:
                continue

            window_high = highs[i - n : i + n + 1]
            window_low = lows[i - n : i + n + 1]
            if highs[i] == np.max(window_high) and np.sum(window_high == highs[i]) == 1:
                raw_swings.append(("RESISTANCE", highs[i], atr_val, confirm_close_time))
            if lows[i] == np.min(window_low) and np.sum(window_low == lows[i]) == 1:
                raw_swings.append(("SUPPORT", lows[i], atr_val, confirm_close_time))

        # Cluster nearby swings into zones
        zones: list[SnRZone] = []
        for kind, price, atr_val, confirmed_at in raw_swings:
            pad = atr_val * self.params.zone_padding_atr_mult
            matched = None
            for z in zones:
                if z.kind == kind and abs(z.level - price) <= pad * 2.0:
                    matched = z
                    break
            if matched is None:
                z_id = f"{kind}_{int(confirmed_at.timestamp())}_{round(price, 2)}"
                zones.append(
                    SnRZone(
                        zone_id=z_id,
                        kind=kind,
                        level=price,
                        low=price - pad,
                        high=price + pad,
                        touches=1,
                        confirmed_at=confirmed_at,
                    )
                )
            else:
                new_touches = matched.touches + 1
                new_level = (matched.level * matched.touches + price) / new_touches
                matched.touches = new_touches
                matched.level = new_level
                matched.low = min(matched.low, price - pad)
                matched.high = max(matched.high, price + pad)
                matched.confirmed_at = confirmed_at

        # Filter by min_touches and invalidate zones broken by subsequent closed HTF bars <= as_of_utc
        valid_zones: list[SnRZone] = []
        for z in zones:
            if z.touches < self.params.min_zone_touches:
                continue
            for idx in range(len(df)):
                bar_close_time = times.iloc[idx] + bar_dur
                if bar_close_time <= z.confirmed_at or bar_close_time > as_of_utc:
                    continue
                if z.kind == "SUPPORT" and closes[idx] < z.low:
                    z.broken = True
                    break
                if z.kind == "RESISTANCE" and closes[idx] > z.high:
                    z.broken = True
                    break
            if not z.broken:
                valid_zones.append(z)
        return valid_zones

    @staticmethod
    def _is_bullish_confirmation(prev_bar: pd.Series, cur_bar: pd.Series) -> tuple[bool, str]:
        o, h, l, c = float(cur_bar["open"]), float(cur_bar["high"]), float(cur_bar["low"]), float(cur_bar["close"])
        candle_range = h - l
        if candle_range <= 0:
            return False, ""
        lower_wick = min(o, c) - l
        # Bullish pin bar (lower wick >= 50% of range and close in upper half)
        if lower_wick >= 0.50 * candle_range and c >= (l + 0.50 * candle_range):
            return True, "BULLISH_PIN_BAR"
        # Bullish engulfing
        po, pc = float(prev_bar["open"]), float(prev_bar["close"])
        if pc < po and c > o and c >= po and o <= pc:
            return True, "BULLISH_ENGULFING"
        return False, ""

    @staticmethod
    def _is_bearish_confirmation(prev_bar: pd.Series, cur_bar: pd.Series) -> tuple[bool, str]:
        o, h, l, c = float(cur_bar["open"]), float(cur_bar["high"]), float(cur_bar["low"]), float(cur_bar["close"])
        candle_range = h - l
        if candle_range <= 0:
            return False, ""
        upper_wick = h - max(o, c)
        # Bearish pin bar (upper wick >= 50% of range and close in lower half)
        if upper_wick >= 0.50 * candle_range and c <= (h - 0.50 * candle_range):
            return True, "BEARISH_PIN_BAR"
        # Bearish engulfing
        po, pc = float(prev_bar["open"]), float(prev_bar["close"])
        if pc > po and c < o and c <= po and o >= pc:
            return True, "BEARISH_ENGULFING"
        return False, ""

    def evaluate(
        self,
        *,
        canonical_symbol: str,
        htf_df: pd.DataFrame,
        ltf_df: pd.DataFrame,
        current_bid: float,
        current_ask: float,
        used_zone_counts: dict[str, int] | None = None,
        bars_since_last_sl: int | None = None,
    ) -> TradeSignal:
        if len(ltf_df) < 20 or len(htf_df) < max(20, self.params.htf_ema_period):
            return TradeSignal(SignalAction.HOLD, canonical_symbol, reason="INSUFFICIENT_BARS")

        # Cooldown guard after Stop Loss (anti re-entry loop)
        if (
            bars_since_last_sl is not None
            and bars_since_last_sl < self.params.cooldown_bars_after_sl
        ):
            return TradeSignal(SignalAction.HOLD, canonical_symbol, reason="COOLDOWN_AFTER_SL")

        ltf = ltf_df.reset_index(drop=True)
        ltf_bar_dur = _infer_bar_duration(ltf)
        cur = ltf.iloc[-1]
        prev = ltf.iloc[-2]
        as_of_utc = pd.Timestamp(cur["time"], tz="UTC") if pd.Timestamp(cur["time"]).tzinfo is None else pd.Timestamp(cur["time"]).tz_convert("UTC")
        as_of_close_utc = as_of_utc + ltf_bar_dur

        ltf_atr_series = compute_atr(ltf, 14)
        ltf_atr = float(ltf_atr_series.iloc[-1]) if pd.notna(ltf_atr_series.iloc[-1]) else 0.0
        cur_range = float(cur["high"]) - float(cur["low"])
        if ltf_atr <= 0 or cur_range <= 0 or cur_range < ltf_atr * self.params.min_candle_atr_mult:
            return TradeSignal(SignalAction.HOLD, canonical_symbol, reason="WEAK_OR_ZERO_CANDLE")

        # Filter HTF bars strictly closed on or before as_of_close_utc (memoized per closed HTF bar)
        htf_times = pd.to_datetime(htf_df["time"], utc=True)
        htf_bar_dur = _infer_bar_duration(htf_df)
        closed_mask = (htf_times + htf_bar_dur) <= as_of_close_utc
        closed_count = int(closed_mask.sum())
        if closed_count < 20:
            return TradeSignal(SignalAction.HOLD, canonical_symbol, reason="INSUFFICIENT_HTF_CLOSED")

        last_htf_ts = htf_times[closed_mask].iloc[-1]
        cache_key = (canonical_symbol, closed_count, last_htf_ts)
        if self._htf_cache_key == cache_key:
            htf_bias = self._htf_cache_bias
            zones = self._htf_cache_zones
        else:
            htf_closed = htf_df.loc[closed_mask].reset_index(drop=True)
            htf_closed["time"] = pd.to_datetime(htf_closed["time"], utc=True)

            htf_bias = "NEUTRAL"
            if self.params.use_htf_ema_filter and len(htf_closed) >= self.params.htf_ema_period:
                ema_val = float(
                    htf_closed["close"].ewm(span=self.params.htf_ema_period, adjust=False).mean().iloc[-1]
                )
                last_htf_close = float(htf_closed["close"].iloc[-1])
                htf_bias = "BULL" if last_htf_close >= ema_val else "BEAR"

            zones = self.build_confirmed_zones(htf_closed, as_of_close_utc)
            self._htf_cache_key = cache_key
            self._htf_cache_bias = htf_bias
            self._htf_cache_zones = zones

        if not zones:
            return TradeSignal(SignalAction.HOLD, canonical_symbol, reason="NO_VALID_ZONES")

        used_counts = used_zone_counts or {}
        spread = max(0.0, current_ask - current_bid)
        sl_buffer = ltf_atr * self.params.sl_buffer_atr_mult

        # Check BUY setups at active Support zones
        is_bull, bull_pattern = self._is_bullish_confirmation(prev, cur)
        if is_bull and htf_bias in ("BULL", "NEUTRAL"):
            for z in sorted([z for z in zones if z.kind == "SUPPORT"], key=lambda x: -x.level):
                if used_counts.get(z.zone_id, 0) >= self.params.max_trades_per_zone:
                    continue
                touched = float(cur["low"]) <= z.high and float(cur["close"]) >= z.low
                if not touched:
                    continue
                entry = current_ask  # BUY executes at ASK
                sl = min(z.low, float(cur["low"])) - sl_buffer
                risk_dist = entry - sl
                if risk_dist <= 0:
                    continue
                # Find nearest resistance above entry (if any)
                opp = [rz.low for rz in zones if rz.kind == "RESISTANCE" and rz.low > entry]
                min_tp = entry + risk_dist * self.params.min_rr_ratio
                if opp:
                    nearest_res = min(opp) - sl_buffer
                    if nearest_res < min_tp:
                        continue  # Insufficient room to opposite resistance -> SKIP
                    tp = max(min_tp, nearest_res)
                else:
                    tp = min_tp
                return TradeSignal(
                    action=SignalAction.BUY,
                    canonical_symbol=canonical_symbol,
                    entry_price=round(entry, 5),
                    stop_loss=round(sl, 5),
                    take_profit=round(tp, 5),
                    zone_id=z.zone_id,
                    reason=f"SNR_SUPPORT_{bull_pattern}",
                    metadata={
                        "zone_level": round(z.level, 5),
                        "zone_touches": z.touches,
                        "htf_bias": htf_bias,
                        "spread": round(spread, 5),
                    },
                )

        # Check SELL setups at active Resistance zones
        is_bear, bear_pattern = self._is_bearish_confirmation(prev, cur)
        if is_bear and htf_bias in ("BEAR", "NEUTRAL"):
            for z in sorted([z for z in zones if z.kind == "RESISTANCE"], key=lambda x: x.level):
                if used_counts.get(z.zone_id, 0) >= self.params.max_trades_per_zone:
                    continue
                touched = float(cur["high"]) >= z.low and float(cur["close"]) <= z.high
                if not touched:
                    continue
                entry = current_bid  # SELL executes at BID
                # SELL SL is triggered by ASK, so buffer includes actual spread
                sl = max(z.high, float(cur["high"])) + sl_buffer + spread
                risk_dist = sl - entry
                if risk_dist <= 0:
                    continue
                opp = [sz.high for sz in zones if sz.kind == "SUPPORT" and sz.high < entry]
                min_tp = entry - risk_dist * self.params.min_rr_ratio
                if opp:
                    nearest_sup = max(opp) + sl_buffer + spread
                    if nearest_sup > min_tp:
                        continue  # Insufficient room to opposite support -> SKIP
                    tp = min(min_tp, nearest_sup)
                else:
                    tp = min_tp
                return TradeSignal(
                    action=SignalAction.SELL,
                    canonical_symbol=canonical_symbol,
                    entry_price=round(entry, 5),
                    stop_loss=round(sl, 5),
                    take_profit=round(tp, 5),
                    zone_id=z.zone_id,
                    reason=f"SNR_RESISTANCE_{bear_pattern}",
                    metadata={
                        "zone_level": round(z.level, 5),
                        "zone_touches": z.touches,
                        "htf_bias": htf_bias,
                        "spread": round(spread, 5),
                    },
                )

        return TradeSignal(SignalAction.HOLD, canonical_symbol, reason="NO_SETUP")
