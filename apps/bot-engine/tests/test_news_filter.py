"""Unit tests for HighImpactNewsFilter (CPI/NFP/FOMC) and RiskManager Gate 2 integration."""

from datetime import UTC, datetime
from pathlib import Path

import httpx

from tradefx_bot.core.config import RiskConfig, SymbolSessionRule
from tradefx_bot.mt5.connector import MT5_ORDER_FILLING_IOC, SymbolSpec
from tradefx_bot.risk.risk_manager import PortfolioState, RiskManager
from tradefx_bot.sessions.news_filter import EconomicEvent, HighImpactNewsFilter


def _sample_events() -> list[EconomicEvent]:
    return [
        EconomicEvent(
            title="Non-Farm Employment Change",
            country="USD",
            impact="High",
            event_time_utc=datetime(2026, 12, 24, 13, 30, tzinfo=UTC),
        ),
        EconomicEvent(
            title="BOJ Press Conference",
            country="JPY",
            impact="High",
            event_time_utc=datetime(2026, 12, 24, 10, 0, tzinfo=UTC),
        ),
        EconomicEvent(
            title="Natural Gas Storage",
            country="USD",
            impact="Low",
            event_time_utc=datetime(2026, 12, 24, 15, 30, tzinfo=UTC),
        ),
    ]


def test_news_filter_blocks_xauusd_inside_buffer_and_exempts_btcusd() -> None:
    nf = HighImpactNewsFilter(
        enabled=True,
        before_minutes=30,
        after_minutes=30,
        currencies=("USD",),
        apply_to_symbols=("XAUUSD",),
        events=_sample_events(),
    )

    # 13:15 UTC is 15m before USD NFP (13:30 UTC) -> XAUUSD BLOCKED, BTCUSD EXEMPT
    inside = datetime(2026, 12, 24, 13, 15, tzinfo=UTC)
    dec_gold = nf.evaluate(inside, "XAUUSD")
    dec_btc = nf.evaluate(inside, "BTCUSD")
    assert dec_gold.blocked is True
    assert "Non-Farm Employment Change" in dec_gold.reason
    assert dec_btc.blocked is False

    # 14:05 UTC is 35m after USD NFP -> CLEAR
    after = datetime(2026, 12, 24, 14, 5, tzinfo=UTC)
    assert nf.evaluate(after, "XAUUSD").blocked is False

    # 10:00 UTC JPY High & 15:30 UTC USD Low -> must NOT block XAUUSD
    assert nf.evaluate(datetime(2026, 12, 24, 10, 0, tzinfo=UTC), "XAUUSD").blocked is False
    assert nf.evaluate(datetime(2026, 12, 24, 15, 30, tzinfo=UTC), "XAUUSD").blocked is False


def test_news_filter_disk_cache_and_http_fail_open(tmp_path: Path) -> None:
    payload = [
        {"title": "CPI m/m", "country": "USD", "impact": "High", "date": "2026-12-24T13:30:00Z"},
    ]
    calls = {"count": 0}

    def ok_handler(_req: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        return httpx.Response(200, json=payload)

    cache_file = tmp_path / "news_cache.json"
    nf1 = HighImpactNewsFilter(
        cache_path=cache_file,
        client=httpx.Client(transport=httpx.MockTransport(ok_handler)),
    )
    ev1 = nf1.refresh_if_stale()
    assert len(ev1) == 1
    assert calls["count"] == 1
    assert cache_file.exists()

    # Second instance reads from fresh disk cache without hitting network
    def fail_handler(_req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline")

    nf2 = HighImpactNewsFilter(
        cache_path=cache_file,
        client=httpx.Client(transport=httpx.MockTransport(fail_handler)),
    )
    ev2 = nf2.refresh_if_stale()
    assert len(ev2) == 1
    assert nf2.evaluate(datetime(2026, 12, 24, 13, 25, tzinfo=UTC), "XAUUSD").blocked is True

    # Offline with no cache fails open safely (does not crash)
    nf_offline = HighImpactNewsFilter(
        cache_path=tmp_path / "missing.json",
        client=httpx.Client(transport=httpx.MockTransport(fail_handler)),
    )
    assert nf_offline.refresh_if_stale() == []
    assert nf_offline.evaluate(datetime(2026, 12, 24, 13, 25, tzinfo=UTC), "XAUUSD").blocked is False


def test_risk_manager_gate2_blocks_entry_during_high_impact_usd_news() -> None:
    nf = HighImpactNewsFilter(events=_sample_events())
    rm = RiskManager(RiskConfig(risk_per_trade_pct=0.5, min_rr_ratio=2.0), news_filter=nf)
    spec = SymbolSpec(
        canonical_symbol="XAUUSD",
        broker_symbol="XAUUSDm",
        digits=3,
        point=0.001,
        spread_points=18,
        bid=2650.0,
        ask=2650.18,
        volume_min=0.01,
        volume_max=50.0,
        volume_step=0.01,
        trade_stops_level=10,
        trade_freeze_level=5,
        filling_mode=MT5_ORDER_FILLING_IOC,
        filling_mode_name="IOC",
        contract_size=100.0,
        swap_mode=0,
        swap_long=0.0,
        swap_short=0.0,
    )
    rule = SymbolSessionRule(
        canonical_symbol="XAUUSD",
        broker_symbol="XAUUSDm",
        max_spread_points=35,
        max_deviation_points=30,
        session_london=True,
        session_new_york=True,
    )
    portfolio = PortfolioState(
        balance=10000,
        equity=10000,
        free_margin=10000,
        margin_used=0,
        initial_balance=10000,
        high_water_mark=10000,
        daily_start_balance=10000,
        daily_start_equity=10000,
    )

    # 13:20 UTC is during London+NY overlap, right before USD NFP (13:30 UTC) -> BLOCKED!
    dec = rm.evaluate_entry(
        utc_now=datetime(2026, 12, 24, 13, 20, tzinfo=UTC),
        side="BUY",
        entry_price=2650.0,
        stop_loss=2640.0,
        take_profit=2670.0,
        symbol_spec=spec,
        symbol_rule=rule,
        portfolio=portfolio,
        profit_calc=lambda s, sym, vol, o, c: (c - o) * vol * 100.0,
        margin_calc=lambda s, sym, vol, p: 100.0,
    )
    assert dec.approved is False
    assert dec.reason.startswith("HIGH_IMPACT_NEWS:USD:")
