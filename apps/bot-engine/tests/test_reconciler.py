"""Unit tests for Closed-Trade Reconciler (partial closes, deal.reason) & Midnight DD Recovery."""

from datetime import UTC, datetime
from types import SimpleNamespace

from tradefx_bot.sync.reconciler import (
    DEAL_ENTRY_IN,
    DEAL_ENTRY_OUT,
    aggregate_closed_deals,
    reconstruct_daily_start_balance,
)


def test_aggregate_closed_deals_handles_partial_closes_and_broker_sl_magic_zero() -> None:
    deals = [
        # Original BUY 0.10 lot opened by bot (magic=8801)
        SimpleNamespace(
            ticket=1001, position_id=5001, magic=8801, entry=DEAL_ENTRY_IN, type=0,
            symbol="XAUUSDm", volume=0.10, price=2650.0, profit=0.0, swap=0.0, commission=-0.35,
            reason=3, time=1766600000,
        ),
        # Partial close 0.04 lot manually
        SimpleNamespace(
            ticket=1002, position_id=5001, magic=0, entry=DEAL_ENTRY_OUT, type=1,
            symbol="XAUUSDm", volume=0.04, price=2660.0, profit=40.0, swap=0.0, commission=-0.14,
            reason=0, time=1766603600,
        ),
        # Remaining 0.06 lot hit TP (broker sets magic=0, reason=5 TP_HIT)
        SimpleNamespace(
            ticket=1003, position_id=5001, magic=0, entry=DEAL_ENTRY_OUT, type=1,
            symbol="XAUUSDm", volume=0.06, price=2670.0, profit=120.0, swap=-1.50, commission=-0.21,
            reason=5, time=1766607200,
        ),
        # Unrelated manual trade (magic=0 on both IN and OUT -> must be ignored)
        SimpleNamespace(
            ticket=2001, position_id=9999, magic=0, entry=DEAL_ENTRY_IN, type=0,
            symbol="XAUUSDm", volume=0.05, price=2650.0, profit=0.0, swap=0.0, commission=0.0,
            reason=0, time=1766600000,
        ),
        SimpleNamespace(
            ticket=2002, position_id=9999, magic=0, entry=DEAL_ENTRY_OUT, type=1,
            symbol="XAUUSDm", volume=0.05, price=2655.0, profit=25.0, swap=0.0, commission=0.0,
            reason=0, time=1766601000,
        ),
    ]

    closed = aggregate_closed_deals(
        deals,
        magic_number=8801,
        broker_to_canonical={"XAUUSDm": "XAUUSD"},
        server_offset_seconds=0,
    )
    assert len(closed) == 1
    tr = closed[0]
    assert tr.mt5_position_id == 5001
    assert tr.side == "BUY"
    assert tr.filled_volume == 0.10
    # Weighted avg close price = (0.04*2660 + 0.06*2670) / 0.10 = 2666.0
    assert tr.close_price == 2666.0
    assert tr.close_reason == "TP_HIT"
    assert tr.swap == -1.50
    assert tr.commission == -0.70
    assert tr.net_profit == 157.80
    assert len(tr.close_deals_json) == 2


def test_reconstruct_daily_start_balance_preserves_loss_after_midnight_reboot() -> None:
    deals_today = [
        SimpleNamespace(entry=DEAL_ENTRY_OUT, profit=-150.0, swap=-2.0, commission=-3.0),
    ]
    # Current balance is 9,845 after losing 155 today -> 00:00 starting balance was 10,000!
    start_bal = reconstruct_daily_start_balance(
        current_balance=9_845.0,
        deals_since_midnight=deals_today,
    )
    assert start_bal == 10_000.0
    assert datetime.now(UTC).tzinfo is not None
