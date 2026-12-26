"""Supply & Demand Impulse Base Strategy (RBD/DBR/RBR/DBD, Anti-Repaint, Bid/Ask Aware)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np
import pandas as pd

from tradefx_bot.core.config import SnDStrategyParams
from tradefx_bot.strategies.base import BaseStrategy, SignalAction, TradeSignal
from tradefx_bot.strategies.utils import (
    compute_atr,
    infer_bar_dur_ns,
    is_bearish_confirmation,
    is_bullish_confirmation,
    series_to_utc_ns,
)


@dataclass
class SnDZone:
    zone_id: str
    kind: Literal["DEMAND", "SUPPLY"]
    low: float
    high: float
    confirmed_at_ns: int
    impulse_bar_idx: int
    broken: bool = False


class SnDStrategy(BaseStrategy):
    """Detects fresh HTF Supply/Demand base-impulse zones and enters on LTF retests."""

    code = "SND_V1"
    supports_precomputed_atr = True

    def __init__(self, params: SnDStrategyParams | None = None) -> None:
        self.params = params or SnDStrategyParams()
        self._htf_cache_key: tuple[str, int, int] | None = None
        self._htf_cache_bias: Literal["BULL", "BEAR", "NEUTRAL"] = "NEUTRAL"
        self._htf_cache_zones: list[SnDZone] = []

    def build_confirmed_zones(
        self, htf_df: pd.DataFrame, as_of_utc: pd.Timestamp
    ) -> list[SnDZone]:
        """Builds unmitigated/unbroken HTF SnD zones confirmed strictly on or before as_of_utc."""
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
        opens = htf_df["open"].to_numpy(dtype=float)
        highs = htf_df["high"].to_numpy(dtype=float)
        lows = htf_df["low"].to_numpy(dtype=float)
        closes = htf_df["close"].to_numpy(dtype=float)
        close_times_ns = times_ns + bar_dur_ns

        total_bars = len(highs)
        min_start = max(14, total_bars - self.params.max_zone_age_htf_bars)
        zones: list[SnDZone] = []

        # Base candle at i-1, impulse departure candle at i (confirmed when bar i closes)
        for i in range(min_start + 1, total_bars):
            confirm_ns = int(close_times_ns[i])
            if confirm_ns > as_of_ns:
                break
            atr_val = atr_vals[i - 1]
            if not np.isfinite(atr_val) or atr_val <= 0:
                continue

            base_body = abs(closes[i - 1] - opens[i - 1])
            imp_body = abs(closes[i] - opens[i])
            if base_body > atr_val * self.params.base_body_max_atr_mult:
                continue
            if imp_body < atr_val * self.params.impulse_body_atr_mult:
                continue

            is_bull_imp = closes[i] > opens[i] and closes[i] > highs[i - 1]
            is_bear_imp = closes[i] < opens[i] and closes[i] < lows[i - 1]
            if not is_bull_imp and not is_bear_imp:
                continue

            if is_bull_imp:
                z_low = float(lows[i - 1])
                z_high = float(max(opens[i - 1], closes[i - 1]))
                if z_high <= z_low:
                    continue
                z_id = f"DEM_{confirm_ns // 1_000_000_000}_{round(z_low, 2)}"
                zones.append(
                    SnDZone(
                        zone_id=z_id,
                        kind="DEMAND",
                        low=z_low,
                        high=z_high,
                        confirmed_at_ns=confirm_ns,
                        impulse_bar_idx=i,
                    )
                )
            else:
                z_low = float(min(opens[i - 1], closes[i - 1]))
                z_high = float(highs[i - 1])
                if z_high <= z_low:
                    continue
                z_id = f"SUP_{confirm_ns // 1_000_000_000}_{round(z_high, 2)}"
                zones.append(
                    SnDZone(
                        zone_id=z_id,
                        kind="SUPPLY",
                        low=z_low,
                        high=z_high,
                        confirmed_at_ns=confirm_ns,
                        impulse_bar_idx=i,
                    )
                )

        # Invalidate zones broken by any closed HTF bar after confirmation
        end_idx = int(np.searchsorted(close_times_ns, as_of_ns, side="right"))
        valid: list[SnDZone] = []
        for z in zones:
            start_idx = z.impulse_bar_idx + 1
            if start_idx < end_idx:
                sub_closes = closes[start_idx:end_idx]
                if (z.kind == "DEMAND" and bool(np.any(sub_closes < z.low))) or (
                    z.kind == "SUPPLY" and bool(np.any(sub_closes > z.high))
                ):
                    z.broken = True
            if not z.broken:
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
        if len(ltf_df) < 20 or len(htf_df) < max(20, self.params.htf_ema_period):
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

        allow_mom = not self.params.require_pattern
        is_bull, bull_pat = is_bullish_confirmation(
            prev_o, prev_c, cur_o, cur_h, cur_l, cur_c, allow_momentum=allow_mom
        )
        is_bear, bear_pat = is_bearish_confirmation(
            prev_o, prev_c, cur_o, cur_h, cur_l, cur_c, allow_momentum=allow_mom
        )
        if not is_bull and not is_bear:
            return TradeSignal(SignalAction.HOLD, canonical_symbol, reason="NO_CANDLE_CONFIRMATION")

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
        min_sl_dist = ltf_atr * self.params.min_sl_atr_mult

        if is_bull and htf_bias in ("BULL", "NEUTRAL"):
            for z in sorted([z for z in zones if z.kind == "DEMAND"], key=lambda x: -x.high):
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
                    reason=f"SND_DEMAND_{bull_pat}",
                    metadata={"htf_bias": htf_bias, "spread": round(spread, 5)},
                )

        if is_bear and htf_bias in ("BEAR", "NEUTRAL"):
            for z in sorted([z for z in zones if z.kind == "SUPPLY"], key=lambda x: x.low):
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
                    reason=f"SND_SUPPLY_{bear_pat}",
                    metadata={"htf_bias": htf_bias, "spread": round(spread, 5)},
                )

        return TradeSignal(SignalAction.HOLD, canonical_symbol, reason="NO_SETUP")
