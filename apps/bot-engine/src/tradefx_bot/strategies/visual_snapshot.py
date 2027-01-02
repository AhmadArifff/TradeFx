"""Visual Market Analysis Snapshot builder for TradingView Lightweight Charts + Zone Marking."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import numpy as np
import pandas as pd

from tradefx_bot.core.config import timeframe_to_minutes
from tradefx_bot.risk.entry_scorer import estimate_plan_sizing, score_entry_setup
from tradefx_bot.strategies.base import BaseStrategy, SignalAction
from tradefx_bot.strategies.path_forecaster import build_structural_path_forecast
from tradefx_bot.strategies.smc_strategy import SMCStrategy
from tradefx_bot.strategies.snd_strategy import SnDStrategy
from tradefx_bot.strategies.snr_multi_tf import SnRMultiTFStrategy
from tradefx_bot.strategies.utils import compute_atr, infer_bar_dur_ns, series_to_utc_ns


def _select_nearest_zones(
    zones: list[dict[str, Any]], current_mid: float, max_per_side: int = 4
) -> list[dict[str, Any]]:
    """Keep up to N closest BULL zones and N closest BEAR zones to avoid chart clutter."""
    bulls = [z for z in zones if z["polarity"] == "BULL"]
    bears = [z for z in zones if z["polarity"] == "BEAR"]

    def _dist(z: dict[str, Any]) -> float:
        if z["low"] <= current_mid <= z["high"]:
            return 0.0
        return min(abs(current_mid - z["low"]), abs(current_mid - z["high"]))

    bulls.sort(key=_dist)
    bears.sort(key=_dist)
    selected = bulls[:max_per_side] + bears[:max_per_side]
    selected.sort(key=lambda z: z["high"], reverse=True)
    return selected


def _build_verdict(
    *,
    action: SignalAction,
    signal_reason: str,
    htf_bias: str,
    spread_ok: bool,
    spread_points: int,
    max_spread_points: int,
    session_ok: bool,
    session_reason: str,
    news_blocked: bool,
    news_reason: str,
    market_closed_weekend: bool,
    nearest_bull: dict[str, Any] | None,
    nearest_bear: dict[str, Any] | None,
) -> tuple[str, str]:
    if market_closed_weekend:
        return (
            "PASAR TUTUP (AKHIR PEKAN)",
            "Menampilkan 120 candle terakhir dan zona aktif untuk persiapan sesi Senin.",
        )
    if news_blocked:
        return ("TERBLOKIR NEWS HIGH-IMPACT", f"Filter berita USD aktif: {news_reason}.")
    if not session_ok:
        return ("DI LUAR SESI TRADING", f"Menunggu sesi aktif ({session_reason}).")
    if not spread_ok:
        return (
            "SPREAD MELEBAR",
            f"Spread saat ini {spread_points} pt melebihi batas aman {max_spread_points} pt.",
        )
    if action == SignalAction.BUY:
        return ("SINYAL BUY TERDETEKSI", f"Setup valid: {signal_reason} searah bias {htf_bias}.")
    if action == SignalAction.SELL:
        return ("SINYAL SELL TERDETEKSI", f"Setup valid: {signal_reason} searah bias {htf_bias}.")

    if htf_bias == "BULL" and nearest_bull:
        return (
            "MENUNGGU PULLBACK ZONA BUY",
            (
                f"Bias HTF BULLISH. Menunggu harga retest {nearest_bull['label']} "
                f"(jarak {nearest_bull['distance_pts']} pt) + konfirmasi candle M15 ({signal_reason})."
            ),
        )
    if htf_bias == "BEAR" and nearest_bear:
        return (
            "MENUNGGU PULLBACK ZONA SELL",
            (
                f"Bias HTF BEARISH. Menunggu harga retest {nearest_bear['label']} "
                f"(jarak {nearest_bear['distance_pts']} pt) + konfirmasi candle M15 ({signal_reason})."
            ),
        )
    return (
        "OBSERVASI PASAR (WAIT)",
        f"Belum ada konfirmasi setup valid pada candle penutupan terakhir ({signal_reason}).",
    )


def build_market_analysis_snapshot(
    *,
    account_id: str,
    owner_id: str,
    strategy: BaseStrategy,
    canonical_symbol: str,
    broker_symbol: str,
    timeframe: str,
    display_df: pd.DataFrame,
    htf_df: pd.DataFrame,
    ltf_df: pd.DataFrame,
    current_bid: float,
    current_ask: float,
    digits: int,
    point: float,
    spread_points: int,
    max_spread_points: int,
    session_ok: bool,
    session_reason: str,
    news_blocked: bool,
    news_reason: str,
    market_closed_weekend: bool = False,
    used_zone_counts: dict[str, int] | None = None,
    account_balance: float = 0.0,
    account_currency: str = "USD",
    risk_per_trade_pct: float = 0.5,
    daily_dd_used_pct: float = 0.0,
    volume_min: float = 0.01,
    volume_step: float = 0.01,
    volume_max: float = 100.0,
    profit_calc: Callable[[str, str, float, float, float], float] | None = None,
    data_dir: Path | None = None,
    max_candles: int = 120,
    max_zones_per_side: int = 4,
) -> dict[str, Any]:
    """Builds a compact, anti-repaint visual chart + zone marking payload for Supabase."""
    used = used_zone_counts or {}
    current_mid = (current_bid + current_ask) / 2.0 if (current_bid > 0 and current_ask > 0) else float(display_df["close"].iloc[-1])

    # 1. Compact OHLCV candles (strictly ascending unique Unix seconds)
    disp_times_ns = series_to_utc_ns(display_df["time"])
    disp_tail_start = max(0, len(display_df) - max_candles)
    candles_json: list[dict[str, Any]] = []
    seen_times: set[int] = set()
    for idx in range(disp_tail_start, len(display_df)):
        t_sec = int(disp_times_ns[idx] // 1_000_000_000)
        if t_sec in seen_times:
            continue
        seen_times.add(t_sec)
        row = display_df.iloc[idx]
        candles_json.append(
            {
                "time": t_sec,
                "open": round(float(row["open"]), digits),
                "high": round(float(row["high"]), digits),
                "low": round(float(row["low"]), digits),
                "close": round(float(row["close"]), digits),
            }
        )

    # 2. EMA series aligned to displayed candles
    ema_period = int(getattr(strategy.params, "htf_ema_period", 50))
    ema_vals = display_df["close"].ewm(span=ema_period, adjust=False).mean().to_numpy(dtype=float)
    ema_series_json: list[dict[str, Any]] = []
    seen_ema: set[int] = set()
    for idx in range(disp_tail_start, len(display_df)):
        t_sec = int(disp_times_ns[idx] // 1_000_000_000)
        val = ema_vals[idx]
        if t_sec in seen_ema or not np.isfinite(val):
            continue
        seen_ema.add(t_sec)
        ema_series_json.append({"time": t_sec, "value": round(float(val), digits)})

    # Zero-Bar-Lag Live Boundary Guard (matches TradingView exact forming bar on live markets)
    if not market_closed_weekend and candles_json and current_bid > 0:
        tf_sec = timeframe_to_minutes(timeframe, default=15) * 60
        now_sec = int(datetime.now(UTC).timestamp())
        now_bucket = (now_sec // tf_sec) * tf_sec
        live_px = round(float(current_bid), digits)
        last_bar = candles_json[-1]
        if last_bar["time"] == now_bucket:
            last_bar["close"] = live_px
            last_bar["high"] = max(last_bar["high"], live_px)
            last_bar["low"] = min(last_bar["low"], live_px)
        elif now_bucket > last_bar["time"] and (now_bucket - last_bar["time"]) <= tf_sec * 3:
            open_px = last_bar["close"]
            candles_json.append(
                {
                    "time": now_bucket,
                    "open": open_px,
                    "high": max(open_px, live_px),
                    "low": min(open_px, live_px),
                    "close": live_px,
                }
            )
            if len(candles_json) > max_candles:
                candles_json = candles_json[-max_candles:]
            if ema_series_json:
                alpha = 2.0 / (ema_period + 1.0)
                next_ema = alpha * live_px + (1.0 - alpha) * float(ema_series_json[-1]["value"])
                ema_series_json.append({"time": now_bucket, "value": round(next_ema, digits)})
                if len(ema_series_json) > max_candles:
                    ema_series_json = ema_series_json[-max_candles:]

    # 3. Anti-repaint HTF closed window & zones from active strategy
    ltf_times_ns = series_to_utc_ns(ltf_df["time"])
    ltf_bar_dur_ns = infer_bar_dur_ns(ltf_times_ns, default_minutes=15)
    as_of_close_ns = int(ltf_times_ns[-1]) + ltf_bar_dur_ns
    as_of_close_utc = pd.Timestamp(as_of_close_ns, tz="UTC")

    htf_times_ns = series_to_utc_ns(htf_df["time"])
    htf_bar_dur_ns = infer_bar_dur_ns(htf_times_ns, default_minutes=60)
    closed_end = int(np.searchsorted(htf_times_ns + htf_bar_dur_ns, as_of_close_ns, side="right"))
    htf_closed = htf_df.iloc[:closed_end] if closed_end >= 20 else htf_df

    ema_bias: Literal["BULL", "BEAR", "NEUTRAL"] = "NEUTRAL"
    if len(htf_closed) >= ema_period:
        htf_ema = float(htf_closed["close"].ewm(span=ema_period, adjust=False).mean().iloc[-1])
        ema_bias = "BULL" if float(htf_closed["close"].iloc[-1]) >= htf_ema else "BEAR"

    bos_bias: Literal["BULL", "BEAR", "NEUTRAL"] = "NEUTRAL"
    htf_bias: Literal["BULL", "BEAR", "NEUTRAL"] = ema_bias
    htf_tf_label = str(getattr(strategy.params, "htf_timeframe", "H1"))
    ltf_tf_label = str(getattr(strategy.params, "ltf_timeframe", "M15"))

    raw_zones: list[dict[str, Any]] = []
    if isinstance(strategy, SMCStrategy):
        bos_bias = strategy.detect_bos_bias(htf_closed, as_of_close_ns)
        if strategy.params.require_bos and strategy.params.use_htf_ema_filter:
            htf_bias = bos_bias if bos_bias == ema_bias else "NEUTRAL"
        elif strategy.params.require_bos:
            htf_bias = bos_bias
        else:
            htf_bias = ema_bias

        fvgs = strategy.build_confirmed_fvgs(htf_closed, as_of_close_utc)
        for z in fvgs:
            pol: Literal["BULL", "BEAR"] = "BULL" if z.kind == "BULL_FVG" else "BEAR"
            dist_pts = (
                0
                if z.low <= current_mid <= z.high
                else round(min(abs(current_mid - z.low), abs(current_mid - z.high)) / point)
            )
            raw_zones.append(
                {
                    "id": z.zone_id,
                    "kind": z.kind,
                    "polarity": pol,
                    "label": f"{'BULL FVG' if pol == 'BULL' else 'BEAR FVG'} ({htf_tf_label})",
                    "low": round(z.low, digits),
                    "high": round(z.high, digits),
                    "start_time": int(z.confirmed_at_ns // 1_000_000_000),
                    "touches": 1,
                    "used_count": int(used.get(z.zone_id, 0)),
                    "distance_pts": dist_pts,
                }
            )
    elif isinstance(strategy, SnDStrategy):
        if not strategy.params.use_htf_ema_filter:
            htf_bias = "NEUTRAL"
        snd_zones = strategy.build_confirmed_zones(htf_closed, as_of_close_utc)
        for z in snd_zones:
            pol = "BULL" if z.kind == "DEMAND" else "BEAR"
            dist_pts = (
                0
                if z.low <= current_mid <= z.high
                else round(min(abs(current_mid - z.low), abs(current_mid - z.high)) / point)
            )
            raw_zones.append(
                {
                    "id": z.zone_id,
                    "kind": z.kind,
                    "polarity": pol,
                    "label": f"{z.kind} ({htf_tf_label})",
                    "low": round(z.low, digits),
                    "high": round(z.high, digits),
                    "start_time": int(z.confirmed_at_ns // 1_000_000_000),
                    "touches": 1,
                    "used_count": int(used.get(z.zone_id, 0)),
                    "distance_pts": dist_pts,
                }
            )
    elif isinstance(strategy, SnRMultiTFStrategy):
        if not strategy.params.use_htf_ema_filter:
            htf_bias = "NEUTRAL"
        snr_zones = strategy.build_confirmed_zones(htf_closed, as_of_close_utc)
        for z in snr_zones:
            pol = "BULL" if z.kind == "SUPPORT" else "BEAR"
            dist_pts = (
                0
                if z.low <= current_mid <= z.high
                else round(min(abs(current_mid - z.low), abs(current_mid - z.high)) / point)
            )
            raw_zones.append(
                {
                    "id": z.zone_id,
                    "kind": z.kind,
                    "polarity": pol,
                    "label": f"{z.kind} x{z.touches} ({htf_tf_label})",
                    "low": round(z.low, digits),
                    "high": round(z.high, digits),
                    "start_time": int(z.confirmed_at_ns // 1_000_000_000),
                    "touches": z.touches,
                    "used_count": int(used.get(z.zone_id, 0)),
                    "distance_pts": dist_pts,
                }
            )

    selected_zones = _select_nearest_zones(raw_zones, current_mid, max_per_side=max_zones_per_side)

    # 4. Evaluate real strategy signal on latest closed bar
    sig = strategy.evaluate(
        canonical_symbol=canonical_symbol,
        htf_df=htf_df,
        ltf_df=ltf_df,
        current_bid=current_bid,
        current_ask=current_ask,
        used_zone_counts=used,
    )

    bull_zones = sorted(
        [z for z in selected_zones if z["polarity"] == "BULL"], key=lambda z: z["distance_pts"]
    )
    bear_zones = sorted(
        [z for z in selected_zones if z["polarity"] == "BEAR"], key=lambda z: z["distance_pts"]
    )
    nearest_bull = bull_zones[0] if bull_zones else None
    nearest_bear = bear_zones[0] if bear_zones else None

    spread_ok = spread_points <= max_spread_points
    verdict_title, verdict_detail = _build_verdict(
        action=sig.action,
        signal_reason=sig.reason,
        htf_bias=htf_bias,
        spread_ok=spread_ok,
        spread_points=spread_points,
        max_spread_points=max_spread_points,
        session_ok=session_ok,
        session_reason=session_reason,
        news_blocked=news_blocked,
        news_reason=news_reason,
        market_closed_weekend=market_closed_weekend,
        nearest_bull=nearest_bull,
        nearest_bear=nearest_bear,
    )

    # 5. Build deterministic Entry Plan & 6-Factor Risk Score (LOW / MEDIUM / HIGH RISK)
    ltf_atr_series = compute_atr(ltf_df, 14)
    ltf_atr = (
        float(ltf_atr_series.iloc[-1])
        if len(ltf_atr_series) > 0 and pd.notna(ltf_atr_series.iloc[-1])
        else max(point * 100.0, current_mid * 0.002)
    )
    spread_price = max(0.0, current_ask - current_bid)
    sl_buf_mult = float(getattr(strategy.params, "sl_buffer_atr_mult", 1.0))
    min_sl_mult = float(getattr(strategy.params, "min_sl_atr_mult", 1.0))
    target_rr = float(getattr(strategy.params, "min_rr_ratio", 2.0))

    plan_side: Literal["BUY", "SELL"] | None = None
    plan_zone: dict[str, Any] | None = None
    plan_status: Literal["TRIGGERED_NOW", "PLANNED_PULLBACK", "NO_ZONE"] = "NO_ZONE"
    plan_entry = 0.0
    plan_sl = 0.0
    plan_tp = 0.0

    if sig.action in (SignalAction.BUY, SignalAction.SELL) and sig.entry_price and sig.stop_loss and sig.take_profit:
        plan_side = "BUY" if sig.action == SignalAction.BUY else "SELL"
        plan_status = "TRIGGERED_NOW"
        plan_entry = float(sig.entry_price)
        plan_sl = float(sig.stop_loss)
        plan_tp = float(sig.take_profit)
        plan_zone = next((z for z in selected_zones if z["id"] == sig.zone_id), nearest_bull if plan_side == "BUY" else nearest_bear)
    else:
        if htf_bias == "BULL" and nearest_bull:
            plan_side, plan_zone = "BUY", nearest_bull
        elif htf_bias == "BEAR" and nearest_bear:
            plan_side, plan_zone = "SELL", nearest_bear
        elif nearest_bull and nearest_bear:
            if nearest_bull["distance_pts"] <= nearest_bear["distance_pts"]:
                plan_side, plan_zone = "BUY", nearest_bull
            else:
                plan_side, plan_zone = "SELL", nearest_bear
        elif nearest_bull:
            plan_side, plan_zone = "BUY", nearest_bull
        elif nearest_bear:
            plan_side, plan_zone = "SELL", nearest_bear

        if plan_side and plan_zone:
            plan_status = "PLANNED_PULLBACK"
            sl_buf = ltf_atr * sl_buf_mult
            min_sl_dist = ltf_atr * min_sl_mult
            if plan_side == "BUY":
                in_zone = plan_zone["low"] <= current_mid <= plan_zone["high"]
                plan_entry = current_ask if in_zone else float(plan_zone["high"])
                plan_sl = min(float(plan_zone["low"]) - sl_buf, plan_entry - min_sl_dist)
                risk_dist = max(plan_entry - plan_sl, point * 10.0)
                plan_tp = plan_entry + risk_dist * target_rr
            else:
                in_zone = plan_zone["low"] <= current_mid <= plan_zone["high"]
                plan_entry = current_bid if in_zone else float(plan_zone["low"])
                plan_sl = max(
                    float(plan_zone["high"]) + sl_buf + spread_price,
                    plan_entry + min_sl_dist + spread_price,
                )
                risk_dist = max(plan_sl - plan_entry, point * 10.0)
                plan_tp = plan_entry - risk_dist * target_rr

    entry_plan: dict[str, Any] | None = None
    if plan_side and plan_entry > 0 and plan_sl > 0 and plan_tp > 0:
        risk_dist = abs(plan_entry - plan_sl)
        reward_dist = abs(plan_tp - plan_entry)
        rr_actual = round(reward_dist / max(risk_dist, 1e-9), 2)
        sl_atr_actual = round(risk_dist / max(ltf_atr, 1e-9), 2)
        sizing = estimate_plan_sizing(
            side=plan_side,
            broker_symbol=broker_symbol,
            entry_price=plan_entry,
            stop_loss=plan_sl,
            take_profit=plan_tp,
            account_balance=account_balance,
            risk_per_trade_pct=risk_per_trade_pct,
            volume_min=volume_min,
            volume_step=volume_step,
            volume_max=volume_max,
            profit_calc=profit_calc,
        )
        assessment = score_entry_setup(
            side=plan_side,
            htf_bias=htf_bias,
            ema_bias=ema_bias,
            bos_bias=bos_bias,
            has_zone=plan_zone is not None,
            zone_used_count=int(plan_zone["used_count"]) if plan_zone else 0,
            rr_ratio=rr_actual,
            spread_points=spread_points,
            max_spread_points=max_spread_points,
            session_ok=session_ok,
            session_reason=session_reason,
            news_blocked=news_blocked,
            news_reason=news_reason,
            market_closed_weekend=market_closed_weekend,
            daily_dd_used_pct=daily_dd_used_pct,
            sl_atr_mult=sl_atr_actual,
            lot_exceeds_risk_budget=bool(sizing["lot_exceeds_risk_budget"]),
        )
        entry_plan = {
            "status": plan_status,
            "side": plan_side,
            "scenario_label": (
                f"{plan_side} SIGNAL AKTIF"
                if plan_status == "TRIGGERED_NOW"
                else f"RENCANA {plan_side} PULLBACK"
            ),
            "zone_label": plan_zone["label"] if plan_zone else "-",
            "distance_pts": int(plan_zone["distance_pts"]) if plan_zone else 0,
            "entry_price": round(plan_entry, digits),
            "stop_loss": round(plan_sl, digits),
            "take_profit": round(plan_tp, digits),
            "rr_ratio": rr_actual,
            "sl_atr_mult": sl_atr_actual,
            "currency": account_currency,
            **sizing,
            **assessment.to_dict(),
        }

    # 6. Build Probabilistic Structural Path Forecast + Historical Pattern Matching (%)
    forecast = build_structural_path_forecast(
        canonical_symbol=canonical_symbol,
        timeframe=timeframe,
        display_df=display_df,
        current_mid=current_mid,
        digits=digits,
        htf_bias=htf_bias,
        entry_plan=entry_plan,
        nearest_bull_zone=nearest_bull,
        nearest_bear_zone=nearest_bear,
        data_dir=data_dir,
    )

    return {
        "account_id": account_id,
        "owner_id": owner_id,
        "canonical_symbol": canonical_symbol,
        "broker_symbol": broker_symbol,
        "timeframe": timeframe,
        "strategy_code": strategy.code,
        "price_digits": digits,
        "point_size": point,
        "candles_json": candles_json,
        "zones_json": selected_zones,
        "ema_series_json": ema_series_json,
        "analysis_summary_json": {
            "strategy_code": strategy.code,
            "htf_timeframe": htf_tf_label,
            "ltf_timeframe": ltf_tf_label,
            "htf_bias": htf_bias,
            "bos_bias": bos_bias,
            "ema_bias": ema_bias,
            "ema_period": ema_period,
            "current_bid": round(current_bid, digits),
            "current_ask": round(current_ask, digits),
            "current_mid": round(current_mid, digits),
            "spread_points": spread_points,
            "max_spread_points": max_spread_points,
            "spread_ok": spread_ok,
            "session_ok": session_ok,
            "session_reason": session_reason,
            "news_blocked": news_blocked,
            "news_reason": news_reason,
            "market_closed_weekend": market_closed_weekend,
            "signal_action": sig.action.value,
            "signal_reason": sig.reason,
            "verdict_title": verdict_title,
            "verdict_detail": verdict_detail,
            "nearest_bull_zone": nearest_bull,
            "nearest_bear_zone": nearest_bear,
            "active_zones_total": len(raw_zones),
            "displayed_zones_count": len(selected_zones),
            "entry_plan": entry_plan,
            "forecast": forecast,
        },
        "updated_at": datetime.now(UTC).isoformat(),
    }
