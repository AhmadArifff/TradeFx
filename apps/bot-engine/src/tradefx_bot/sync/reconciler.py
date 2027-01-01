"""Closed-Trade Reconciler (history_deals_get -> trades) & Midnight Daily Balance Recovery."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from tradefx_bot.mt5.retcodes import map_deal_reason

# MT5 ENUM_DEAL_ENTRY constants
DEAL_ENTRY_IN = 0
DEAL_ENTRY_OUT = 1
DEAL_ENTRY_INOUT = 2
DEAL_ENTRY_OUT_BY = 3


@dataclass(frozen=True)
class ReconciledClosedTrade:
    mt5_position_id: int
    entry_deal_ticket: int | None
    magic_number: int
    canonical_symbol: str
    broker_symbol: str
    side: str
    filled_volume: float
    open_price: float
    close_price: float
    commission: float
    swap: float
    net_profit: float
    mt5_close_reason_code: int | None
    close_reason: str
    close_deals_json: list[dict[str, Any]]
    opened_at: str
    closed_at: str


def aggregate_closed_deals(
    deals: list[Any],
    *,
    magic_number: int,
    broker_to_canonical: dict[str, str],
    server_offset_seconds: int = 0,
) -> list[ReconciledClosedTrade]:
    """Groups MT5 history deals by position_id, handling partial closes accurately."""
    by_pos: dict[int, list[Any]] = defaultdict(list)
    for d in deals:
        pos_id = int(getattr(d, "position_id", 0))
        if pos_id <= 0:
            continue
        by_pos[pos_id].append(d)

    closed_trades: list[ReconciledClosedTrade] = []
    for pos_id, pos_deals in by_pos.items():
        # Filter to bot magic (note: broker SL/TP OUT deals sometimes have magic=0,
        # so check magic on IN deal OR any deal in the same position_id!)
        magics = {int(getattr(d, "magic", 0)) for d in pos_deals}
        if magic_number not in magics:
            continue

        in_deals = [d for d in pos_deals if int(getattr(d, "entry", -1)) == DEAL_ENTRY_IN]
        out_deals = [
            d
            for d in pos_deals
            if int(getattr(d, "entry", -1)) in (DEAL_ENTRY_OUT, DEAL_ENTRY_INOUT, DEAL_ENTRY_OUT_BY)
        ]
        if not out_deals:
            continue

        ref_in = in_deals[0] if in_deals else out_deals[0]
        broker_sym = str(getattr(ref_in, "symbol", ""))
        canonical_sym = broker_to_canonical.get(broker_sym, broker_sym)

        # Determine original position side from IN deal (type 0=BUY, 1=SELL) or inverse of OUT deal
        if in_deals:
            side = "BUY" if int(getattr(ref_in, "type", 0)) == 0 else "SELL"
        else:
            side = "SELL" if int(getattr(out_deals[0], "type", 0)) == 0 else "BUY"

        in_vol = sum(float(getattr(d, "volume", 0.0)) for d in in_deals)
        out_vol = sum(float(getattr(d, "volume", 0.0)) for d in out_deals)
        filled_vol = round(in_vol if in_vol > 0 else out_vol, 4)

        if in_deals and in_vol > 0:
            open_price = sum(
                float(getattr(d, "price", 0.0)) * float(getattr(d, "volume", 0.0)) for d in in_deals
            ) / in_vol
        else:
            open_price = float(getattr(out_deals[0], "price", 0.0))

        close_price = (
            sum(float(getattr(d, "price", 0.0)) * float(getattr(d, "volume", 0.0)) for d in out_deals)
            / out_vol
            if out_vol > 0
            else float(getattr(out_deals[-1], "price", 0.0))
        )

        total_commission = round(sum(float(getattr(d, "commission", 0.0)) for d in pos_deals), 2)
        total_swap = round(sum(float(getattr(d, "swap", 0.0)) for d in pos_deals), 2)
        total_profit = sum(float(getattr(d, "profit", 0.0)) for d in out_deals)
        net_profit = round(total_profit + total_swap + total_commission, 2)

        last_out = max(out_deals, key=lambda d: int(getattr(d, "time", 0)))
        reason_code = int(getattr(last_out, "reason", 0))
        close_reason = map_deal_reason(reason_code)

        open_epoch = min(int(getattr(d, "time", 0)) for d in pos_deals) - server_offset_seconds
        close_epoch = int(getattr(last_out, "time", 0)) - server_offset_seconds

        close_deals_payload = [
            {
                "deal_ticket": int(getattr(d, "ticket", 0)),
                "volume": float(getattr(d, "volume", 0.0)),
                "price": float(getattr(d, "price", 0.0)),
                "profit": float(getattr(d, "profit", 0.0)),
                "swap": float(getattr(d, "swap", 0.0)),
                "commission": float(getattr(d, "commission", 0.0)),
                "reason_code": int(getattr(d, "reason", 0)),
            }
            for d in out_deals
        ]

        closed_trades.append(
            ReconciledClosedTrade(
                mt5_position_id=pos_id,
                entry_deal_ticket=int(getattr(ref_in, "ticket", 0)) if in_deals else None,
                magic_number=magic_number,
                canonical_symbol=canonical_sym,
                broker_symbol=broker_sym,
                side=side,
                filled_volume=filled_vol,
                open_price=round(open_price, 5),
                close_price=round(close_price, 5),
                commission=total_commission,
                swap=total_swap,
                net_profit=net_profit,
                mt5_close_reason_code=reason_code,
                close_reason=close_reason,
                close_deals_json=close_deals_payload,
                opened_at=datetime.fromtimestamp(open_epoch, tz=UTC).isoformat(),
                closed_at=datetime.fromtimestamp(close_epoch, tz=UTC).isoformat(),
            )
        )
    return closed_trades


def reconstruct_daily_start_balance(
    *,
    current_balance: float,
    deals_since_midnight: list[Any],
) -> float:
    """Rebuilds true 00:00 starting balance if bot rebooted across midnight (prevents DD erasure)."""
    realized_today = sum(
        float(getattr(d, "profit", 0.0))
        + float(getattr(d, "swap", 0.0))
        + float(getattr(d, "commission", 0.0))
        for d in deals_since_midnight
        if int(getattr(d, "entry", -1)) in (DEAL_ENTRY_OUT, DEAL_ENTRY_INOUT, DEAL_ENTRY_OUT_BY)
    )
    return round(current_balance - realized_today, 2)


def midnight_utc_window(utc_now: datetime, reset_tz: str) -> tuple[datetime, datetime]:
    """Returns (start_of_day_in_reset_tz_as_utc, utc_now + 1h buffer) for MT5 history query."""
    local_now = utc_now.astimezone(ZoneInfo(reset_tz))
    local_start = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
    return local_start.astimezone(UTC), utc_now + timedelta(hours=1)
