"""Multi-Timeframe Support & Resistance Strategy (Fast NumPy-Backed, Anti-Repaint, Bid/Ask Aware)."""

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
    confirmed_at_ns: int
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


def _series_to_utc_ns(series: pd.Series) -> np.ndarray:
    ts = pd.to_datetime(series, utc=True).dt.as_unit("ns")
    return ts.astype("int64").to_numpy(dtype=np.int64)


def _infer_bar_dur_ns(times_ns: np.ndarray, default_minutes: int = 60) -> int:
    if len(times_ns) < 2:
        return default_minutes * 60 * 1_000_000_000
    diffs = np.diff(times_ns)
    pos = diffs[diffs > 0]
    if len(pos) == 0:
        return default_minutes * 60 * 1_000_000_000
    return int(np.median(pos))


class SnRMultiTFStrategy(BaseStrategy):
    """Detects HTF (H1/H4) confirmed SnR zones and triggers entries on closed LTF (M15) bars."""

    code = "SNR_MULTI_TF_V1"

    def __init__(self, params: SnRStrategyParams | None = None) -> None:
        self.params = params or SnRStrategyParams()
        self._htf_cache_key: tuple[str, int, int] | None = None
        self._htf_cache_bias: Literal["BULL", "BEAR", "NEUTRAL"] = "NEUTRAL"
        self._htf_cache_zones: list[SnRZone] = []

    def build_confirmed_zones(
        self, htf_df: pd.DataFrame, as_of_utc: pd.Timestamp
    ) -> list[SnRZone]:
        """Builds HTF SnR zones using strictly confirmed fractals (NumPy fast path, zero look-ahead)."""
        n = self.params.fractal_period
        if len(htf_df) < max(2 * n + 1, 20):
            return []

        times_ns = _series_to_utc_ns(htf_df["time"])
        bar_dur_ns = _infer_bar_dur_ns(times_ns, default_minutes=60)
        as_of_ts = pd.Timestamp(as_of_utc)
        as_of_ns = int(
            (as_of_ts.tz_convert("UTC") if as_of_ts.tzinfo else as_of_ts.tz_localize("UTC"))
            .as_unit("ns")
            .value
        )

        atr_vals = compute_atr(htf_df, 14).to_numpy(dtype=float)
        highs = htf_df["high"].to_numpy(dtype=float)
        lows = htf_df["low"].to_numpy(dtype=float)
        closes = htf_df["close"].to_numpy(dtype=float)
        close_times_ns = times_ns + bar_dur_ns

        raw_swings: list[tuple[Literal["SUPPORT", "RESISTANCE"], float, float, int]] = []
        limit = len(highs) - n
        for i in range(n, limit):
            confirm_close_ns = int(close_times_ns[i + n])
            if confirm_close_ns > as_of_ns:
                break
            atr_val = atr_vals[i]
            if not np.isfinite(atr_val) or atr_val <= 0:
                continue

            w_hi = highs[i - n : i + n + 1]
            w_lo = lows[i - n : i + n + 1]
            hi_i = highs[i]
            lo_i = lows[i]
            if hi_i == w_hi.max() and int(np.count_nonzero(w_hi == hi_i)) == 1:
                raw_swings.append(("RESISTANCE", hi_i, atr_val, confirm_close_ns))
            if lo_i == w_lo.min() and int(np.count_nonzero(w_lo == lo_i)) == 1:
                raw_swings.append(("SUPPORT", lo_i, atr_val, confirm_close_ns))

        zones: list[SnRZone] = []
        pad_mult = self.params.zone_padding_atr_mult
        for kind, price, atr_val, confirmed_ns in raw_swings:
            pad = atr_val * pad_mult
            matched = None
            for z in zones:
                if z.kind == kind and abs(z.level - price) <= pad * 2.0:
                    matched = z
                    break
            if matched is None:
                z_id = f"{kind}_{confirmed_ns // 1_000_000_000}_{round(price, 2)}"
                zones.append(
                    SnRZone(
                        zone_id=z_id,
                        kind=kind,
                        level=price,
                        low=price - pad,
                        high=price + pad,
                        touches=1,
                        confirmed_at_ns=confirmed_ns,
                    )
                )
            else:
                new_touches = matched.touches + 1
                matched.level = (matched.level * matched.touches + price) / new_touches
                matched.touches = new_touches
                matched.low = min(matched.low, price - pad)
                matched.high = max(matched.high, price + pad)
                matched.confirmed_at_ns = confirmed_ns

        valid_zones: list[SnRZone] = []
        for z in zones:
            if z.touches < self.params.min_zone_touches:
                continue
            start_idx = int(np.searchsorted(close_times_ns, z.confirmed_at_ns, side="right"))
            end_idx = int(np.searchsorted(close_times_ns, as_of_ns, side="right"))
            if start_idx < end_idx:
                sub_closes = closes[start_idx:end_idx]
                if (z.kind == "SUPPORT" and bool(np.any(sub_closes < z.low))) or (
                    z.kind == "RESISTANCE" and bool(np.any(sub_closes > z.high))
                ):
                    z.broken = True
            if not z.broken:
                valid_zones.append(z)
        return valid_zones

    @staticmethod
    def _is_bullish_confirmation(po: float, pc: float, o: float, h: float, l: float, c: float) -> tuple[bool, str]:
        candle_range = h - l
        if candle_range <= 0:
            return False, ""
        lower_wick = min(o, c) - l
        if lower_wick >= 0.50 * candle_range and c >= (l + 0.50 * candle_range):
            return True, "BULLISH_PIN_BAR"
        if pc < po and c > o and c >= po and o <= pc:
            return True, "BULLISH_ENGULFING"
        return False, ""

    @staticmethod
    def _is_bearish_confirmation(po: float, pc: float, o: float, h: float, l: float, c: float) -> tuple[bool, str]:
        candle_range = h - l
        if candle_range <= 0:
            return False, ""
        upper_wick = h - max(o, c)
        if upper_wick >= 0.50 * candle_range and c <= (h - 0.50 * candle_range):
            return True, "BEARISH_PIN_BAR"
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
        precomputed_ltf_atr: float | None = None,
    ) -> TradeSignal:
        if len(ltf_df) < 20 or len(htf_df) < max(20, self.params.htf_ema_period):
            return TradeSignal(SignalAction.HOLD, canonical_symbol, reason="INSUFFICIENT_BARS")

        if (
            bars_since_last_sl is not None
            and bars_since_last_sl < self.params.cooldown_bars_after_sl
        ):
            return TradeSignal(SignalAction.HOLD, canonical_symbol, reason="COOLDOWN_AFTER_SL")

        # Fast path check on last 2 LTF candles before touching HTF at all
        cur_o = float(ltf_df["open"].iloc[-1])
        cur_h = float(ltf_df["high"].iloc[-1])
        cur_l = float(ltf_df["low"].iloc[-1])
        cur_c = float(ltf_df["close"].iloc[-1])
        prev_o = float(ltf_df["open"].iloc[-2])
        prev_c = float(ltf_df["close"].iloc[-2])

        if precomputed_ltf_atr is not None:
            ltf_atr = precomputed_ltf_atr
        else:
            s_atr = compute_atr(ltf_df, 14)
            ltf_atr = float(s_atr.iloc[-1]) if pd.notna(s_atr.iloc[-1]) else 0.0

        cur_range = cur_h - cur_l
        if not np.isfinite(ltf_atr) or ltf_atr <= 0 or cur_range <= 0 or cur_range < ltf_atr * self.params.min_candle_atr_mult:
            return TradeSignal(SignalAction.HOLD, canonical_symbol, reason="WEAK_OR_ZERO_CANDLE")

        is_bull, bull_pattern = self._is_bullish_confirmation(prev_o, prev_c, cur_o, cur_h, cur_l, cur_c)
        is_bear, bear_pattern = self._is_bearish_confirmation(prev_o, prev_c, cur_o, cur_h, cur_l, cur_c)
        if not is_bull and not is_bear:
            return TradeSignal(SignalAction.HOLD, canonical_symbol, reason="NO_CANDLE_CONFIRMATION")

        ltf_times_ns = _series_to_utc_ns(ltf_df["time"].iloc[-3:])
        ltf_bar_dur_ns = _infer_bar_dur_ns(ltf_times_ns, default_minutes=15)
        as_of_close_ns = int(ltf_times_ns[-1]) + ltf_bar_dur_ns
        as_of_close_utc = pd.Timestamp(as_of_close_ns, tz="UTC")

        htf_times_ns = _series_to_utc_ns(htf_df["time"])
        htf_bar_dur_ns = _infer_bar_dur_ns(htf_times_ns, default_minutes=60)
        closed_end = int(np.searchsorted(htf_times_ns + htf_bar_dur_ns, as_of_close_ns, side="right"))
        if closed_end < 20:
            return TradeSignal(SignalAction.HOLD, canonical_symbol, reason="INSUFFICIENT_HTF_CLOSED")

        last_htf_ns = int(htf_times_ns[closed_end - 1])
        cache_key = (canonical_symbol, closed_end, last_htf_ns)
        if self._htf_cache_key == cache_key:
            htf_bias = self._htf_cache_bias
            zones = self._htf_cache_zones
        else:
            htf_closed = htf_df.iloc[:closed_end]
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

        if is_bull and htf_bias in ("BULL", "NEUTRAL"):
            for z in sorted([z for z in zones if z.kind == "SUPPORT"], key=lambda x: -x.level):
                if used_counts.get(z.zone_id, 0) >= self.params.max_trades_per_zone:
                    continue
                if not (cur_l <= z.high and cur_c >= z.low):
                    continue
                entry = current_ask
                sl = min(z.low, cur_l) - sl_buffer
                risk_dist = entry - sl
                if risk_dist <= 0:
                    continue
                opp = [rz.low for rz in zones if rz.kind == "RESISTANCE" and rz.low > entry]
                min_tp = entry + risk_dist * self.params.min_rr_ratio
                if opp:
                    nearest_res = min(opp) - sl_buffer
                    if nearest_res < min_tp:
                        continue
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

        if is_bear and htf_bias in ("BEAR", "NEUTRAL"):
            for z in sorted([z for z in zones if z.kind == "RESISTANCE"], key=lambda x: x.level):
                if used_counts.get(z.zone_id, 0) >= self.params.max_trades_per_zone:
                    continue
                if not (cur_h >= z.low and cur_c <= z.high):
                    continue
                entry = current_bid
                sl = max(z.high, cur_h) + sl_buffer + spread
                risk_dist = sl - entry
                if risk_dist <= 0:
                    continue
                opp = [sz.high for sz in zones if sz.kind == "SUPPORT" and sz.high < entry]
                min_tp = entry - risk_dist * self.params.min_rr_ratio
                if opp:
                    nearest_sup = max(opp) + sl_buffer + spread
                    if nearest_sup > min_tp:
                        continue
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
