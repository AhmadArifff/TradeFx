"""Tests for True UTC normalization and DST-aware session filtering."""

from datetime import UTC, datetime

import pandas as pd

from tradefx_bot.core.config import BlackoutWindow, SymbolSessionRule
from tradefx_bot.sessions.utc_and_session import DSTSessionFilter, UTCNormalizer


def _gold_rule() -> SymbolSessionRule:
    return SymbolSessionRule(
        canonical_symbol="XAUUSD",
        broker_symbol="XAUUSDm",
        max_spread_points=35,
        max_deviation_points=30,
        trade_24_7=False,
        allow_weekend=False,
        session_asia=False,
        session_london=True,
        session_new_york=True,
        blackout_windows=[
            BlackoutWindow(tz="UTC", start="21:00", end="22:15", reason="Gold Rollover")
        ],
    )


def _btc_rule() -> SymbolSessionRule:
    return SymbolSessionRule(
        canonical_symbol="BTCUSD",
        broker_symbol="BTCUSDm",
        max_spread_points=300,
        max_deviation_points=300,
        trade_24_7=True,
        allow_weekend=True,
    )


def test_london_dst_shift_summer_vs_winter() -> None:
    sf = DSTSessionFilter()
    rule = _gold_rule()

    # Winter (Jan 15): London is UTC+0 -> 07:30 UTC is 07:30 London (CLOSED)
    winter_closed = datetime(2026, 1, 15, 7, 30, tzinfo=UTC)
    assert sf.evaluate(winter_closed, rule).allowed is False

    # Summer (Jul 15, BST=UTC+1): 07:30 UTC is 08:30 London (OPEN!)
    summer_open = datetime(2026, 7, 15, 7, 30, tzinfo=UTC)
    res = sf.evaluate(summer_open, rule)
    assert res.allowed is True
    assert "LONDON" in res.session_tag


def test_weekend_blocks_gold_but_allows_btc_24_7() -> None:
    sf = DSTSessionFilter()
    saturday_utc = datetime(2026, 12, 26, 10, 0, tzinfo=UTC)

    gold_res = sf.evaluate(saturday_utc, _gold_rule())
    btc_res = sf.evaluate(saturday_utc, _btc_rule())

    assert gold_res.allowed is False
    assert gold_res.reason == "WEEKEND_CLOSED"
    assert btc_res.allowed is True
    assert btc_res.session_tag == "CRYPTO_24_7"


def test_rollover_blackout_blocks_gold() -> None:
    sf = DSTSessionFilter()
    rule = _gold_rule()
    rule.session_asia = True
    rollover_utc = datetime(2026, 12, 24, 21, 30, tzinfo=UTC)
    res = sf.evaluate(rollover_utc, rule)
    assert res.allowed is False
    assert res.reason.startswith("BLACKOUT_WINDOW")


def test_utc_normalizer_removes_broker_offset() -> None:
    # Broker server at UTC+2 (+7200s)
    offset = UTCNormalizer.infer_offset_seconds(1_700_007_205.0, 1_700_000_000.0)
    assert offset == 7200

    normalizer = UTCNormalizer("Etc/GMT-2")
    s = pd.Series([1_700_007_200])
    out = normalizer.normalize_series_from_offset(s, offset)
    assert int(out.iloc[0].timestamp()) == 1_700_000_000
