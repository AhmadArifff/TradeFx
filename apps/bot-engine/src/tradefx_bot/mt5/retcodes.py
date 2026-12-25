"""MT5 trade retcode classifier and deal.reason mapper."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class RetcodeCategory(StrEnum):
    SUCCESS = "SUCCESS"
    PARTIAL_SUCCESS = "PARTIAL_SUCCESS"
    TRANSIENT_RETRY = "TRANSIENT_RETRY"
    MARKET_CLOSED = "MARKET_CLOSED"
    INSUFFICIENT_MARGIN = "INSUFFICIENT_MARGIN"
    ALGO_DISABLED = "ALGO_DISABLED"
    INVALID_FILL = "INVALID_FILL"
    FATAL_REJECT = "FATAL_REJECT"


@dataclass(frozen=True)
class RetcodeInfo:
    code: int
    name: str
    category: RetcodeCategory
    should_retry: bool


RETCODE_TABLE: dict[int, RetcodeInfo] = {
    10004: RetcodeInfo(10004, "TRADE_RETCODE_REQUOTE", RetcodeCategory.TRANSIENT_RETRY, True),
    10009: RetcodeInfo(10009, "TRADE_RETCODE_DONE", RetcodeCategory.SUCCESS, False),
    10010: RetcodeInfo(10010, "TRADE_RETCODE_DONE_PARTIAL", RetcodeCategory.PARTIAL_SUCCESS, False),
    10018: RetcodeInfo(10018, "TRADE_RETCODE_MARKET_CLOSED", RetcodeCategory.MARKET_CLOSED, False),
    10019: RetcodeInfo(
        10019, "TRADE_RETCODE_NO_MONEY", RetcodeCategory.INSUFFICIENT_MARGIN, False
    ),
    10021: RetcodeInfo(10021, "TRADE_RETCODE_PRICE_OFF", RetcodeCategory.TRANSIENT_RETRY, True),
    10027: RetcodeInfo(
        10027, "TRADE_RETCODE_CLIENT_DISABLES_AT", RetcodeCategory.ALGO_DISABLED, False
    ),
    10029: RetcodeInfo(10029, "TRADE_RETCODE_FROZEN", RetcodeCategory.TRANSIENT_RETRY, True),
    10030: RetcodeInfo(10030, "TRADE_RETCODE_INVALID_FILL", RetcodeCategory.INVALID_FILL, False),
}

# MT5 ENUM_DEAL_REASON official numeric codes
DEAL_REASON_MAP: dict[int, str] = {
    0: "MANUAL_MT5",       # DEAL_REASON_CLIENT
    1: "MANUAL_MOBILE",    # DEAL_REASON_MOBILE
    2: "MANUAL_WEB",       # DEAL_REASON_WEB
    3: "BOT_EXPERT",       # DEAL_REASON_EXPERT
    4: "SL_HIT",           # DEAL_REASON_SL
    5: "TP_HIT",           # DEAL_REASON_TP
    6: "STOP_OUT",         # DEAL_REASON_SO
    7: "ROLLOVER",         # DEAL_REASON_ROLLOVER
}


def classify_retcode(code: int) -> RetcodeInfo:
    if code in RETCODE_TABLE:
        return RETCODE_TABLE[code]
    return RetcodeInfo(code, f"TRADE_RETCODE_{code}", RetcodeCategory.FATAL_REJECT, False)


def map_deal_reason(reason_code: int | None) -> str:
    if reason_code is None:
        return "UNKNOWN"
    return DEAL_REASON_MAP.get(int(reason_code), f"MT5_REASON_{reason_code}")
