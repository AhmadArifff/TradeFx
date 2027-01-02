"""Unit tests for the deterministic 6-Factor Entry Risk Scoring Engine."""

from __future__ import annotations

from tradefx_bot.risk.entry_scorer import estimate_plan_sizing, score_entry_setup


def test_low_risk_high_confluence_setup() -> None:
    res = score_entry_setup(
        side="SELL",
        htf_bias="BEAR",
        ema_bias="BEAR",
        bos_bias="BEAR",
        has_zone=True,
        zone_used_count=0,
        rr_ratio=2.5,
        spread_points=640,
        max_spread_points=1500,
        session_ok=True,
        session_reason="24/7 Crypto",
        news_blocked=False,
        news_reason="",
        market_closed_weekend=False,
        daily_dd_used_pct=0.0,
        sl_atr_mult=1.4,
    )
    assert res.score == 100
    assert res.grade == "LOW_RISK"
    assert res.grade_label == "LOW RISK"
    assert len(res.factors) == 6


def test_medium_risk_partial_alignment() -> None:
    res = score_entry_setup(
        side="BUY",
        htf_bias="BULL",
        ema_bias="BULL",
        bos_bias="NEUTRAL",
        has_zone=True,
        zone_used_count=1,
        rr_ratio=2.0,
        spread_points=1100,
        max_spread_points=1500,
        session_ok=True,
        session_reason="London",
        news_blocked=False,
        news_reason="",
        market_closed_weekend=False,
        daily_dd_used_pct=1.4,
        sl_atr_mult=1.5,
    )
    assert 55 <= res.score < 80
    assert res.grade == "MEDIUM_RISK"


def test_high_risk_weekend_or_news_or_counter_trend() -> None:
    res = score_entry_setup(
        side="BUY",
        htf_bias="BEAR",
        ema_bias="BEAR",
        bos_bias="BEAR",
        has_zone=False,
        zone_used_count=0,
        rr_ratio=1.5,
        spread_points=1400,
        max_spread_points=1500,
        session_ok=False,
        session_reason="Weekend",
        news_blocked=True,
        news_reason="CPI",
        market_closed_weekend=True,
        daily_dd_used_pct=2.3,
        sl_atr_mult=1.2,
    )
    assert res.score < 55
    assert res.grade == "HIGH_RISK"


def test_estimate_plan_sizing_detects_min_lot_budget_overflow() -> None:
    # 1 lot loses 15,000,000 IDR -> 0.01 lot loses 150,000 IDR (> 0.5% of 4,000,000 = 20,000 IDR)
    sizing = estimate_plan_sizing(
        side="SELL",
        broker_symbol="BTCUSDm",
        entry_price=48000.0,
        stop_loss=48900.0,
        take_profit=45750.0,
        account_balance=4_000_000.0,
        risk_per_trade_pct=0.5,
        profit_calc=lambda _s, _sym, vol, op, cl: -abs(cl - op) * vol * 16_666.67,
    )
    assert sizing["est_lot"] == 0.01
    assert sizing["lot_exceeds_risk_budget"] is True
    assert sizing["est_risk_money"] is not None
    assert sizing["est_reward_money"] is not None
