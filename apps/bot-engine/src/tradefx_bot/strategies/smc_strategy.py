"""Smart Money Concepts Strategy (Confirmed BOS + Liquidity Sweep + FVG Pullback, Anti-Repaint)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np
import pandas as pd

from tradefx_bot.core.config import SMCStrategyParams
from tradefx_bot.strategies.base import BaseStrategy, SignalAction, TradeSignal
from tradefx_bot.strategies.utils import (
    compute_atr,
    infer_bar_dur_ns,
    is_bearish_confirmation,
    is_bullish_confirmation,
    series_to_utc_ns,
)


@dataclass
class FVGZone:
    zone_id: str
    kind: Literal["BULL_FVG", "BEAR_FVG"]
    low: float
    high: float
    confirmed_at_ns: int
    form_bar_idx: int
    mitigated: bool = False


class SMCStrategy(BaseStrategy):
    """Mechanical, zero-look-ahead SMC: HTF BOS bias + FVG pullback + optional LTF sweep."""

    code = "SMC_V1"
    supports_precomputed_atr = True

    def __init__(self, params: SMCStrategyParams | None = None) -> None:
        self.params = params or SMCStrategyParams()
        self._htf_cache_key: tuple[str, int, int] | None = None
        self._htf_cache_bias: Literal["BULL", "BEAR", "NEUTRAL"] = "NEUTRAL"
        self._htf_cache_zones: list[FVGZone] = []

    def detect_bos_bias(
        self, htf_df: pd.DataFrame, as_of_ns: int
    ) -> Literal["BULL", "BEAR", "NEUTRAL"]:
        """Tracks confirmed fractal swing breaks (BOS) strictly up to as_of_ns."""
        n = self.params.fractal_period
        if len(htf_df) < 2 * n + 5:
            return "NEUTRAL"

        times_ns = series_to_utc_ns(htf_df["time"])
        bar_dur_ns = infer_bar_dur_ns(times_ns, default_minutes=60)
        close_times_ns = times_ns + bar_dur_ns
        highs = htf_df["high"].to_numpy(dtype=float)
        lows = htf_df["low"].to_numpy(dtype=float)
        closes = htf_df["close"].to_numpy(dtype=float)

        last_sh: float | None = None
        last_sl: float | None = None
        bias: Literal["BULL", "BEAR", "NEUTRAL"] = "NEUTRAL"

        end_idx = int(np.searchsorted(close_times_ns, as_of_ns, side="right"))
        for k in range(2 * n, end_idx):
            pivot = k - n
            w_hi = highs[pivot - n : pivot + n + 1]
            w_lo = lows[pivot - n : pivot + n + 1]
            if highs[pivot] == w_hi.max() and int(np.count_nonzero(w_hi == highs[pivot])) == 1:
                last_sh = float(highs[pivot])
            if lows[pivot] == w_lo.min() and int(np.count_nonzero(w_lo == lows[pivot])) == 1:
                last_sl = float(lows[pivot])

            if last_sh is not None and closes[k] > last_sh:
                bias = "BULL"
                last_sh = None  # Wait for new confirmed swing high
            elif last_sl is not None and closes[k] < last_sl:
                bias = "BEAR"
                last_sl = None
        return bias

    def build_confirmed_fvgs(
        self, htf_df: pd.DataFrame, as_of_utc: pd.Timestamp
    ) -> list[FVGZone]:
        """Builds active HTF 3-candle Fair Value Gaps confirmed strictly <= as_of_utc."""
        if len(htf_df) < 20:
            return []

        times_ns = series_to_utc_ns(htf_df["time"])
        bar_dur_ns = infer_bar_dur_ns(times_ns, default_minutes=60)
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

        total = len(highs)
        min_start = max(14, total - self.params.max_fvg_age_htf_bars)
        zones: list[FVGZone] = []

        for i in range(min_start + 2, total):
            confirm_ns = int(close_times_ns[i])
            if confirm_ns > as_of_ns:
                break
            atr_val = atr_vals[i - 1]
            if not np.isfinite(atr_val) or atr_val <= 0:
                continue
            min_gap = atr_val * self.params.fvg_min_gap_atr_mult

            # Bullish FVG: bar[i].low > bar[i-2].high
            if lows[i] - highs[i - 2] >= min_gap:
                z_id = f"BFVG_{confirm_ns // 1_000_000_000}_{round(highs[i - 2], 2)}"
                zones.append(
                    FVGZone(
                        zone_id=z_id,
                        kind="BULL_FVG",
                        low=float(highs[i - 2]),
                        high=float(lows[i]),
                        confirmed_at_ns=confirm_ns,
                        form_bar_idx=i,
                    )
                )
            # Bearish FVG: bar[i-2].low > bar[i].high
            elif lows[i - 2] - highs[i] >= min_gap:
                z_id = f"SFVG_{confirm_ns // 1_000_000_000}_{round(lows[i - 2], 2)}"
                zones.append(
                    FVGZone(
                        zone_id=z_id,
                        kind="BEAR_FVG",
                        low=float(highs[i]),
                        high=float(lows[i - 2]),
                        confirmed_at_ns=confirm_ns,
                        form_bar_idx=i,
                    )
                )

        end_idx = int(np.searchsorted(close_times_ns, as_of_ns, side="right"))
        valid: list[FVGZone] = []
        for z in zones:
            start_idx = z.form_bar_idx + 1
            if start_idx < end_idx:
                sub_closes = closes[start_idx:end_idx]
                if (z.kind == "BULL_FVG" and bool(np.any(sub_closes < z.low))) or (
                    z.kind == "BEAR_FVG" and bool(np.any(sub_closes > z.high))
                ):
                    z.mitigated = True
            if not z.mitigated:
                valid.append(z)
        return valid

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
        if len(ltf_df) < max(20, self.params.sweep_lookback_ltf + 2) or len(htf_df) < max(
            20, self.params.htf_ema_period
        ):
            return TradeSignal(SignalAction.HOLD, canonical_symbol, reason="INSUFFICIENT_BARS")

        if (
            bars_since_last_sl is not None
            and bars_since_last_sl < self.params.cooldown_bars_after_sl
        ):
            return TradeSignal(SignalAction.HOLD, canonical_symbol, reason="COOLDOWN_AFTER_SL")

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
        if (
            not np.isfinite(ltf_atr)
            or ltf_atr <= 0
            or cur_range <= 0
            or cur_range < ltf_atr * self.params.min_candle_atr_mult
        ):
            return TradeSignal(SignalAction.HOLD, canonical_symbol, reason="WEAK_OR_ZERO_CANDLE")

        is_bull, bull_pat = is_bullish_confirmation(
            prev_o, prev_c, cur_o, cur_h, cur_l, cur_c, allow_momentum=True
        )
        is_bear, bear_pat = is_bearish_confirmation(
            prev_o, prev_c, cur_o, cur_h, cur_l, cur_c, allow_momentum=True
        )
        if not is_bull and not is_bear:
            return TradeSignal(SignalAction.HOLD, canonical_symbol, reason="NO_CANDLE_CONFIRMATION")

        # Optional LTF liquidity sweep check (swept prior N-bar low/high and reclaimed)
        lb = self.params.sweep_lookback_ltf
        prior_low = float(ltf_df["low"].iloc[-lb - 1 : -1].min())
        prior_high = float(ltf_df["high"].iloc[-lb - 1 : -1].max())
        bull_sweep = cur_l < prior_low and cur_c > prior_low
        bear_sweep = cur_h > prior_high and cur_c < prior_high

        ltf_times_ns = series_to_utc_ns(ltf_df["time"].iloc[-3:])
        ltf_bar_dur_ns = infer_bar_dur_ns(ltf_times_ns, default_minutes=15)
        as_of_close_ns = int(ltf_times_ns[-1]) + ltf_bar_dur_ns
        as_of_close_utc = pd.Timestamp(as_of_close_ns, tz="UTC")

        htf_times_ns = series_to_utc_ns(htf_df["time"])
        htf_bar_dur_ns = infer_bar_dur_ns(htf_times_ns, default_minutes=60)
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
            bos_bias = self.detect_bos_bias(htf_closed, as_of_close_ns) if self.params.require_bos else "NEUTRAL"
            ema_bias: Literal["BULL", "BEAR", "NEUTRAL"] = "NEUTRAL"
            if self.params.use_htf_ema_filter and len(htf_closed) >= self.params.htf_ema_period:
                ema_val = float(
                    htf_closed["close"].ewm(span=self.params.htf_ema_period, adjust=False).mean().iloc[-1]
                )
                ema_bias = "BULL" if float(htf_closed["close"].iloc[-1]) >= ema_val else "BEAR"

            if self.params.require_bos and self.params.use_htf_ema_filter:
                htf_bias = bos_bias if bos_bias == ema_bias else "NEUTRAL"
            elif self.params.require_bos:
                htf_bias = bos_bias
            else:
                htf_bias = ema_bias

            zones = self.build_confirmed_fvgs(htf_closed, as_of_close_utc)
            self._htf_cache_key = cache_key
            self._htf_cache_bias = htf_bias
            self._htf_cache_zones = zones

        if not zones:
            return TradeSignal(SignalAction.HOLD, canonical_symbol, reason="NO_ACTIVE_FVG")

        used_counts = used_zone_counts or {}
        spread = max(0.0, current_ask - current_bid)
        sl_buffer = ltf_atr * self.params.sl_buffer_atr_mult
        min_sl_dist = ltf_atr * self.params.min_sl_atr_mult

        if (
            is_bull
            and (not self.params.require_bos or htf_bias == "BULL")
            and (not self.params.use_htf_ema_filter or htf_bias == "BULL")
            and (not self.params.require_sweep or bull_sweep)
        ):
            for z in sorted([z for z in zones if z.kind == "BULL_FVG"], key=lambda x: -x.high):
                if used_counts.get(z.zone_id, 0) >= self.params.max_trades_per_zone:
                    continue
                if not (cur_l <= z.high and cur_c >= z.low):
                    continue
                entry = current_ask
                raw_sl = min(z.low, cur_l) - sl_buffer
                sl = min(raw_sl, entry - min_sl_dist)
                risk_dist = entry - sl
                if risk_dist <= 0:
                    continue
                tp = entry + risk_dist * self.params.min_rr_ratio
                return TradeSignal(
                    action=SignalAction.BUY,
                    canonical_symbol=canonical_symbol,
                    entry_price=round(entry, 5),
                    stop_loss=round(sl, 5),
                    take_profit=round(tp, 5),
                    zone_id=z.zone_id,
                    reason=f"SMC_BOS_FVG_{bull_pat}",
                    metadata={
                        "htf_bias": htf_bias,
                        "sweep": bull_sweep,
                        "spread": round(spread, 5),
                    },
                )

        if (
            is_bear
            and (not self.params.require_bos or htf_bias == "BEAR")
            and (not self.params.use_htf_ema_filter or htf_bias == "BEAR")
            and (not self.params.require_sweep or bear_sweep)
        ):
            for z in sorted([z for z in zones if z.kind == "BEAR_FVG"], key=lambda x: x.low):
                if used_counts.get(z.zone_id, 0) >= self.params.max_trades_per_zone:
                    continue
                if not (cur_h >= z.low and cur_c <= z.high):
                    continue
                entry = current_bid
                raw_sl = max(z.high, cur_h) + sl_buffer + spread
                sl = max(raw_sl, entry + min_sl_dist + spread)
                risk_dist = sl - entry
                if risk_dist <= 0:
                    continue
                tp = entry - risk_dist * self.params.min_rr_ratio
                return TradeSignal(
                    action=SignalAction.SELL,
                    canonical_symbol=canonical_symbol,
                    entry_price=round(entry, 5),
                    stop_loss=round(sl, 5),
                    take_profit=round(tp, 5),
                    zone_id=z.zone_id,
                    reason=f"SMC_BOS_FVG_{bear_pat}",
                    metadata={
                        "htf_bias": htf_bias,
                        "sweep": bear_sweep,
                        "spread": round(spread, 5),
                    },
                )

        return TradeSignal(SignalAction.HOLD, canonical_symbol, reason="NO_SETUP")
