"""Probabilistic Structural Path Forecaster + Historical KNN Pattern Matching (NumPy, Anti-Repaint)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import numpy as np
import pandas as pd

from tradefx_bot.core.config import timeframe_to_minutes
from tradefx_bot.strategies.utils import compute_atr, infer_bar_dur_ns, series_to_utc_ns

_PARQUET_CACHE: dict[str, tuple[float, np.ndarray]] = {}


def _load_history_closes(
    data_dir: Path | None, canonical_symbol: str, timeframe: str, live_closes: np.ndarray
) -> np.ndarray:
    """Loads cached Exness historical closes from parquet (if present) and appends live closes."""
    if data_dir is not None:
        path = data_dir / "ohlcv" / f"{canonical_symbol.upper()}_{timeframe.upper()}.parquet"
        if path.exists():
            mtime = path.stat().st_mtime
            key = str(path)
            cached = _PARQUET_CACHE.get(key)
            if cached and cached[0] == mtime:
                hist = cached[1]
            else:
                df = pd.read_parquet(path, columns=["close"])
                hist = df["close"].to_numpy(dtype=float)
                _PARQUET_CACHE[key] = (mtime, hist)
            if len(hist) >= 100:
                # Stitch only the tail that isn't already redundant
                return np.concatenate([hist, live_closes[-60:]]) if len(live_closes) > 0 else hist
    return live_closes


def match_historical_patterns(
    closes: np.ndarray,
    *,
    window: int = 20,
    horizon_bars: tuple[int, int, int] = (4, 8, 16),
    top_k: int = 20,
) -> dict[str, Any]:
    """Finds top-K most similar past return shapes (Cosine Similarity) strictly before current bar."""
    max_h = max(horizon_bars)
    if len(closes) < window + max_h + 30:
        return {
            "sample_count": 0,
            "avg_similarity_pct": 0.0,
            "bull_prob_pct": 50.0,
            "bear_prob_pct": 50.0,
            "horizon_medians": {str(h): 0.0 for h in horizon_bars},
            "pattern_bias": "NEUTRAL",
        }

    safe_closes = np.where(closes > 0, closes, np.nan)
    if np.any(np.isnan(safe_closes)):
        return {
            "sample_count": 0,
            "avg_similarity_pct": 0.0,
            "bull_prob_pct": 50.0,
            "bear_prob_pct": 50.0,
            "horizon_medians": {str(h): 0.0 for h in horizon_bars},
            "pattern_bias": "NEUTRAL",
        }

    rets = np.diff(np.log(safe_closes))
    query = rets[-window:]
    q_norm = float(np.linalg.norm(query))
    if q_norm <= 1e-12:
        return {
            "sample_count": 0,
            "avg_similarity_pct": 0.0,
            "bull_prob_pct": 50.0,
            "bear_prob_pct": 50.0,
            "horizon_medians": {str(h): 0.0 for h in horizon_bars},
            "pattern_bias": "NEUTRAL",
        }
    q_unit = query / q_norm

    # Candidate windows strictly end at least max_h bars before the end of rets (zero look-ahead)
    search_end = len(rets) - window - max_h
    if search_end <= 10:
        return {
            "sample_count": 0,
            "avg_similarity_pct": 0.0,
            "bull_prob_pct": 50.0,
            "bear_prob_pct": 50.0,
            "horizon_medians": {str(h): 0.0 for h in horizon_bars},
            "pattern_bias": "NEUTRAL",
        }

    # Build sliding matrix via stride_tricks (read-only view, near-instant in NumPy)
    shape = (search_end, window)
    strides = (rets.strides[0], rets.strides[0])
    mat = np.lib.stride_tricks.as_strided(rets, shape=shape, strides=strides)
    norms = np.linalg.norm(mat, axis=1)
    valid_mask = norms > 1e-12
    sims = np.full(search_end, -1.0, dtype=float)
    sims[valid_mask] = (mat[valid_mask] @ q_unit) / norms[valid_mask]

    # Greedy non-overlapping top-K selection (min separation = window // 2 bars)
    order = np.argsort(sims)[::-1]
    min_sep = max(5, window // 2)
    picked: list[int] = []
    for idx in order:
        if sims[idx] <= 0.15:
            break
        i_int = int(idx)
        if all(abs(i_int - p) >= min_sep for p in picked):
            picked.append(i_int)
            if len(picked) >= top_k:
                break

    if len(picked) < 5:
        return {
            "sample_count": len(picked),
            "avg_similarity_pct": round(float(np.mean([sims[p] for p in picked]) * 100.0), 1)
            if picked
            else 0.0,
            "bull_prob_pct": 50.0,
            "bear_prob_pct": 50.0,
            "horizon_medians": {str(h): 0.0 for h in horizon_bars},
            "pattern_bias": "NEUTRAL",
        }

    picked_arr = np.array(picked, dtype=int)
    avg_sim = float(np.mean(sims[picked_arr])) * 100.0

    # End close index in safe_closes for window starting at rets[idx] is idx + window
    end_close_indices = picked_arr + window
    base_px = safe_closes[end_close_indices]

    medians: dict[str, float] = {}
    mid_h = horizon_bars[1]
    mid_rets = np.zeros(len(picked_arr), dtype=float)
    for h in horizon_bars:
        fut_px = safe_closes[end_close_indices + h]
        pct_moves = (fut_px - base_px) / base_px
        medians[str(h)] = float(np.median(pct_moves))
        if h == mid_h:
            mid_rets = pct_moves

    bull_ratio = float(np.mean(mid_rets > 0.0)) * 100.0
    bear_ratio = 100.0 - bull_ratio
    pat_bias: Literal["BULL", "BEAR", "NEUTRAL"] = (
        "BULL" if bull_ratio >= 55.0 else ("BEAR" if bear_ratio >= 55.0 else "NEUTRAL")
    )

    return {
        "sample_count": len(picked),
        "avg_similarity_pct": round(max(0.0, min(99.0, avg_sim)), 1),
        "bull_prob_pct": round(bull_ratio, 1),
        "bear_prob_pct": round(bear_ratio, 1),
        "horizon_medians": medians,
        "pattern_bias": pat_bias,
    }


def build_structural_path_forecast(
    *,
    canonical_symbol: str,
    timeframe: str,
    display_df: pd.DataFrame,
    current_mid: float,
    digits: int,
    htf_bias: str,
    entry_plan: dict[str, Any] | None,
    nearest_bull_zone: dict[str, Any] | None,
    nearest_bear_zone: dict[str, Any] | None,
    data_dir: Path | None = None,
) -> dict[str, Any]:
    """Builds transparent probabilistic price-time waypoints + target zone for Chart Forecast Layer."""
    times_ns = series_to_utc_ns(display_df["time"])
    default_min = timeframe_to_minutes(timeframe, default=15)
    bar_sec = max(60, int(infer_bar_dur_ns(times_ns, default_minutes=default_min) // 1_000_000_000))
    last_bar_sec = int(times_ns[-1] // 1_000_000_000)

    live_closes = display_df["close"].to_numpy(dtype=float)
    hist_closes = _load_history_closes(data_dir, canonical_symbol, timeframe, live_closes)
    pat = match_historical_patterns(hist_closes)

    atr_s = compute_atr(display_df, 14)
    bar_atr = (
        float(atr_s.iloc[-1])
        if len(atr_s) > 0 and pd.notna(atr_s.iloc[-1]) and float(atr_s.iloc[-1]) > 0
        else max(current_mid * 0.002, 1.0)
    )
    # Realistic net directional velocity is ~45% of raw bar ATR (accounts for chop/retraces)
    velocity_per_bar = max(bar_atr * 0.45, 1e-6)

    # Determine primary directional bias combining structure (HTF) + historical KNN pattern
    primary_side: Literal["BUY", "SELL"]
    if entry_plan and entry_plan.get("side") in ("BUY", "SELL"):
        primary_side = "BUY" if entry_plan["side"] == "BUY" else "SELL"
    elif htf_bias == "BULL":
        primary_side = "BUY"
    elif htf_bias == "BEAR":
        primary_side = "SELL"
    else:
        primary_side = "BUY" if pat["bull_prob_pct"] >= 50.0 else "SELL"

    pat_dir_prob = pat["bull_prob_pct"] if primary_side == "BUY" else pat["bear_prob_pct"]
    struct_score = float(entry_plan["score"]) if entry_plan and "score" in entry_plan else 55.0
    # Honest blended probability clamped strictly within [35%, 82%] (never claims 100% certainty)
    if pat["sample_count"] >= 5:
        raw_prob = 0.55 * pat_dir_prob + 0.45 * struct_score
    else:
        raw_prob = 0.50 * 50.0 + 0.50 * struct_score
    primary_prob = round(max(35.0, min(82.0, raw_prob)), 1)
    alt_prob = round(100.0 - primary_prob, 1)

    # Waypoint 1: Magnet / Pullback to active zone (or 4-bar historical median drift)
    if entry_plan and entry_plan.get("entry_price"):
        wp1_price = float(entry_plan["entry_price"])
        wp1_note = f"Uji {entry_plan.get('zone_label', 'Zona Aktif')}"
    elif primary_side == "BUY" and nearest_bull_zone:
        wp1_price = float(nearest_bull_zone["high"])
        wp1_note = f"Retest {nearest_bull_zone['label']}"
    elif primary_side == "SELL" and nearest_bear_zone:
        wp1_price = float(nearest_bear_zone["low"])
        wp1_note = f"Retest {nearest_bear_zone['label']}"
    else:
        med4 = float(pat["horizon_medians"].get("4", 0.0))
        wp1_price = current_mid * (1.0 + med4)
        wp1_note = "Estimasi Drift 4 Bar (KNN)"

    bars_to_wp1 = max(2, min(10, round(abs(wp1_price - current_mid) / velocity_per_bar)))
    wp1_time = last_bar_sec + bars_to_wp1 * bar_sec

    # Waypoint 2: Primary Reaction Target (bounded realistic swing / TP 1.5R)
    if entry_plan and entry_plan.get("take_profit") and entry_plan.get("stop_loss"):
        risk_dist = abs(float(entry_plan["entry_price"]) - float(entry_plan["stop_loss"]))
        # Project realistic 1.5R reaction first (matches user 1:1.5 - 1:2 goal)
        step_dist = risk_dist * min(float(entry_plan.get("rr_ratio", 1.5)), 2.0)
        wp2_price = (wp1_price + step_dist) if primary_side == "BUY" else (wp1_price - step_dist)
        wp2_note = f"Target Reaksi {primary_side} (1:{min(float(entry_plan.get('rr_ratio', 1.5)), 2.0):.1f})"
    else:
        sign = 1.0 if primary_side == "BUY" else -1.0
        wp2_price = wp1_price + sign * bar_atr * 3.0
        wp2_note = f"Ekspansi {primary_side} (~3 ATR)"

    bars_wp1_to_wp2 = max(4, min(16, round(abs(wp2_price - wp1_price) / velocity_per_bar)))
    wp2_time = wp1_time + bars_wp1_to_wp2 * bar_sec

    # Waypoint 3: Stabilization / Opposite Zone Check (+4 bars after wp2)
    opp_zone = nearest_bear_zone if primary_side == "BUY" else nearest_bull_zone
    if opp_zone and (
        (primary_side == "BUY" and float(opp_zone["low"]) > wp1_price)
        or (primary_side == "SELL" and float(opp_zone["high"]) < wp1_price)
    ):
        wp3_price = (float(opp_zone["low"]) + float(opp_zone["high"])) / 2.0
        wp3_note = f"Area Reaksi Lawan ({opp_zone['label']})"
    else:
        retrace = (wp1_price - wp2_price) * 0.22
        wp3_price = wp2_price + retrace
        wp3_note = "Konsolidasi / Profit Taking"
    wp3_time = wp2_time + 4 * bar_sec

    # Alternative / Invalidation path (if price breaks through the zone instead of rejecting)
    if entry_plan and entry_plan.get("stop_loss"):
        alt_price = float(entry_plan["stop_loss"])
    else:
        sign = -1.0 if primary_side == "BUY" else 1.0
        alt_price = wp1_price + sign * bar_atr * 2.0
    alt_time = wp1_time + max(4, bars_wp1_to_wp2 // 2) * bar_sec

    # Projected Target Zone box around Waypoint 2 (+/- 0.35 ATR)
    z_half = bar_atr * 0.35
    proj_zone = {
        "low": round(wp2_price - z_half, digits),
        "high": round(wp2_price + z_half, digits),
        "start_time": wp1_time,
        "end_time": wp3_time,
        "polarity": "BULL" if primary_side == "BUY" else "BEAR",
        "label": f"TARGET PREDIKSI {primary_side} ({primary_prob:.0f}%)",
    }

    primary_path = [
        {"time": last_bar_sec, "value": round(current_mid, digits), "label": "NOW", "note": "Harga Saat Ini"},
        {"time": wp1_time, "value": round(wp1_price, digits), "label": "STEP 1", "note": wp1_note},
        {"time": wp2_time, "value": round(wp2_price, digits), "label": "STEP 2", "note": wp2_note},
        {"time": wp3_time, "value": round(wp3_price, digits), "label": "STEP 3", "note": wp3_note},
    ]
    alt_path = [
        {"time": wp1_time, "value": round(wp1_price, digits), "label": "STEP 1", "note": "Titik Uji Zona"},
        {
            "time": alt_time,
            "value": round(alt_price, digits),
            "label": "INVALIDASI",
            "note": f"Breakout Zona ({alt_prob:.0f}%)",
        },
    ]

    return {
        "method": "KNN_PATTERN_20BAR + STRUCTURAL_ATR",
        "primary_side": primary_side,
        "primary_probability_pct": primary_prob,
        "alt_probability_pct": alt_prob,
        "pattern_sample_count": pat["sample_count"],
        "pattern_similarity_pct": pat["avg_similarity_pct"],
        "pattern_bull_pct": pat["bull_prob_pct"],
        "pattern_bear_pct": pat["bear_prob_pct"],
        "bar_seconds": bar_sec,
        "primary_path": primary_path,
        "alt_path": alt_path,
        "projected_zone": proj_zone,
        "disclaimer": (
            "Proyeksi probabilistik berbasis pola historis Exness & kecepatan ATR "
            "(bukan kepastian masa depan). Eksekusi bot tetap menunggu konfirmasi candle tutup & 8-Gate."
        ),
    }
