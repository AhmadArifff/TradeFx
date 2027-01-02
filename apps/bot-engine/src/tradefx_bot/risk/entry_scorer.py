"""Deterministic 6-Factor Entry Confluence & Risk Scoring Engine (LOW / MEDIUM / HIGH RISK)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

RiskGrade = Literal["LOW_RISK", "MEDIUM_RISK", "HIGH_RISK"]


@dataclass(frozen=True)
class ScoreFactor:
    code: str
    label: str
    score: int
    max_score: int
    status: Literal["PASS", "WARN", "FAIL"]
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "label": self.label,
            "score": self.score,
            "max_score": self.max_score,
            "status": self.status,
            "detail": self.detail,
        }


@dataclass(frozen=True)
class EntryRiskAssessment:
    score: int
    grade: RiskGrade
    grade_label: str
    factors: list[ScoreFactor]

    def to_dict(self) -> dict[str, Any]:
        return {
            "score": self.score,
            "grade": self.grade,
            "grade_label": self.grade_label,
            "factors": [f.to_dict() for f in self.factors],
        }


def classify_risk_grade(score: int) -> tuple[RiskGrade, str]:
    if score >= 80:
        return "LOW_RISK", "LOW RISK"
    if score >= 55:
        return "MEDIUM_RISK", "MEDIUM RISK"
    return "HIGH_RISK", "HIGH RISK"


def score_entry_setup(
    *,
    side: Literal["BUY", "SELL"],
    htf_bias: str,
    ema_bias: str,
    bos_bias: str,
    has_zone: bool,
    zone_used_count: int,
    rr_ratio: float,
    spread_points: int,
    max_spread_points: int,
    session_ok: bool,
    session_reason: str,
    news_blocked: bool,
    news_reason: str,
    market_closed_weekend: bool,
    daily_dd_used_pct: float,
    sl_atr_mult: float,
    lot_exceeds_risk_budget: bool = False,
) -> EntryRiskAssessment:
    """Computes an objective 0-100 setup quality score mapped to LOW / MEDIUM / HIGH RISK."""
    side_bias = "BULL" if side == "BUY" else "BEAR"
    factors: list[ScoreFactor] = []

    # 1. HTF Trend Alignment (25 pts)
    if ema_bias == side_bias and bos_bias == side_bias:
        f1 = ScoreFactor("HTF_TREND", "Tren HTF (EMA + BOS)", 25, 25, "PASS", f"EMA & BOS kompak {side_bias}")
    elif ema_bias == side_bias or htf_bias == side_bias:
        f1 = ScoreFactor("HTF_TREND", "Tren HTF (EMA + BOS)", 15, 25, "WARN", f"EMA {ema_bias}, BOS {bos_bias}")
    else:
        f1 = ScoreFactor("HTF_TREND", "Tren HTF (EMA + BOS)", 0, 25, "FAIL", f"Kontra/netral (HTF {htf_bias})")
    factors.append(f1)

    # 2. Zone Quality & Freshness (20 pts)
    if has_zone and zone_used_count == 0:
        f2 = ScoreFactor("ZONE_FRESH", "Kesegaran Zona", 20, 20, "PASS", "Zona Fresh (0x terpakai)")
    elif has_zone and zone_used_count == 1:
        f2 = ScoreFactor("ZONE_FRESH", "Kesegaran Zona", 10, 20, "WARN", "Zona sudah terpakai 1x")
    else:
        f2 = ScoreFactor("ZONE_FRESH", "Kesegaran Zona", 0, 20, "FAIL", "Belum ada zona segar")
    factors.append(f2)

    # 3. Risk-to-Reward Ratio (15 pts)
    if rr_ratio >= 2.5 - 1e-6:
        f3 = ScoreFactor("RR_RATIO", "Risk : Reward", 15, 15, "PASS", f"RR optimal 1:{rr_ratio:.2f}")
    elif rr_ratio >= 2.0 - 1e-6:
        f3 = ScoreFactor("RR_RATIO", "Risk : Reward", 10, 15, "WARN", f"RR standar 1:{rr_ratio:.2f}")
    else:
        f3 = ScoreFactor("RR_RATIO", "Risk : Reward", 0, 15, "FAIL", f"RR rendah 1:{rr_ratio:.2f}")
    factors.append(f3)

    # 4. Spread Cost Efficiency (15 pts)
    max_sp = max(max_spread_points, 1)
    sp_ratio = spread_points / max_sp
    if sp_ratio <= 0.50:
        f4 = ScoreFactor("SPREAD", "Efisiensi Spread", 15, 15, "PASS", f"{spread_points}/{max_sp} pt ({sp_ratio * 100:.0f}%)")
    elif sp_ratio <= 0.85:
        f4 = ScoreFactor("SPREAD", "Efisiensi Spread", 8, 15, "WARN", f"{spread_points}/{max_sp} pt ({sp_ratio * 100:.0f}%)")
    else:
        f4 = ScoreFactor("SPREAD", "Efisiensi Spread", 0, 15, "FAIL", f"Spread tinggi {spread_points}/{max_sp} pt")
    factors.append(f4)

    # 5. Session & High-Impact News Cleanliness (15 pts)
    if market_closed_weekend:
        f5 = ScoreFactor("SESSION_NEWS", "Sesi & News USD", 0, 15, "FAIL", "Pasar tutup akhir pekan")
    elif news_blocked:
        f5 = ScoreFactor("SESSION_NEWS", "Sesi & News USD", 0, 15, "FAIL", f"News High-Impact: {news_reason}")
    elif not session_ok:
        f5 = ScoreFactor("SESSION_NEWS", "Sesi & News USD", 0, 15, "FAIL", f"Di luar sesi ({session_reason})")
    else:
        f5 = ScoreFactor("SESSION_NEWS", "Sesi & News USD", 15, 15, "PASS", "Sesi aktif & News CLEAR")
    factors.append(f5)

    # 6. Daily DD Room, ATR Geometry & Risk Budget Fit (10 pts)
    if lot_exceeds_risk_budget:
        f6 = ScoreFactor("DD_ATR", "Ruang DD & SL ATR", 0, 10, "FAIL", "Lot min melebihi batas risiko/trade")
    elif daily_dd_used_pct < 1.0 and 0.8 <= sl_atr_mult <= 3.5:
        f6 = ScoreFactor("DD_ATR", "Ruang DD & SL ATR", 10, 10, "PASS", f"DD {daily_dd_used_pct:.2f}%, SL {sl_atr_mult:.1f}x ATR")
    elif daily_dd_used_pct < 2.2 and sl_atr_mult > 0:
        f6 = ScoreFactor("DD_ATR", "Ruang DD & SL ATR", 5, 10, "WARN", f"DD {daily_dd_used_pct:.2f}%, SL {sl_atr_mult:.1f}x ATR")
    else:
        f6 = ScoreFactor("DD_ATR", "Ruang DD & SL ATR", 0, 10, "FAIL", f"DD tinggi ({daily_dd_used_pct:.2f}%)")
    factors.append(f6)

    total = sum(f.score for f in factors)
    grade, label = classify_risk_grade(total)
    return EntryRiskAssessment(score=total, grade=grade, grade_label=label, factors=factors)


def estimate_plan_sizing(
    *,
    side: Literal["BUY", "SELL"],
    broker_symbol: str,
    entry_price: float,
    stop_loss: float,
    take_profit: float,
    account_balance: float,
    risk_per_trade_pct: float,
    volume_min: float = 0.01,
    volume_step: float = 0.01,
    volume_max: float = 100.0,
    profit_calc: Callable[[str, str, float, float, float], float] | None = None,
) -> dict[str, Any]:
    """Computes realistic lot, risk money, and reward money using broker profit_calc when available."""
    budget = max(0.0, account_balance * (risk_per_trade_pct / 100.0))
    if profit_calc is None or account_balance <= 0 or abs(entry_price - stop_loss) <= 0:
        return {
            "est_lot": volume_min,
            "est_risk_money": None,
            "est_reward_money": None,
            "risk_pct_actual": None,
            "lot_exceeds_risk_budget": False,
        }

    try:
        loss_1_lot = abs(float(profit_calc(side, broker_symbol, 1.0, entry_price, stop_loss)))
        gain_1_lot = abs(float(profit_calc(side, broker_symbol, 1.0, entry_price, take_profit)))
    except (RuntimeError, ValueError):
        return {
            "est_lot": volume_min,
            "est_risk_money": None,
            "est_reward_money": None,
            "risk_pct_actual": None,
            "lot_exceeds_risk_budget": False,
        }

    if loss_1_lot <= 0:
        return {
            "est_lot": volume_min,
            "est_risk_money": None,
            "est_reward_money": None,
            "risk_pct_actual": None,
            "lot_exceeds_risk_budget": False,
        }

    raw_lot = budget / loss_1_lot
    stepped = int(raw_lot / volume_step) * volume_step
    lot_exceeds = stepped < volume_min
    est_lot = round(min(volume_max, max(volume_min, stepped)), 2)
    est_risk = round(est_lot * loss_1_lot, 2)
    est_reward = round(est_lot * gain_1_lot, 2)
    risk_pct_actual = round((est_risk / account_balance) * 100.0, 2)
    return {
        "est_lot": est_lot,
        "est_risk_money": est_risk,
        "est_reward_money": est_reward,
        "risk_pct_actual": risk_pct_actual,
        "lot_exceeds_risk_budget": lot_exceeds,
    }
