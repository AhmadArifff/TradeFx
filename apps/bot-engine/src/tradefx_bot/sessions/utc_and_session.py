"""True UTC normalizer for MT5 Broker Server Time and DST-aware session filter."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pandas as pd

from tradefx_bot.core.config import BlackoutWindow, SymbolSessionRule

# Standard institutional session hours in their native local timezones (auto-adjusts for DST)
SESSION_WINDOWS: dict[str, tuple[str, time, time]] = {
    "ASIA": ("Asia/Tokyo", time(9, 0), time(15, 0)),
    "LONDON": ("Europe/London", time(8, 0), time(16, 30)),
    "NEW_YORK": ("America/New_York", time(8, 0), time(16, 30)),
}


class UTCNormalizer:
    """Converts MT5 Broker Server timestamps (e.g. EET/EEST or UTC+0) into True UTC."""

    def __init__(self, broker_server_tz: str = "UTC") -> None:
        self.broker_tz = ZoneInfo(broker_server_tz)

    @staticmethod
    def infer_offset_seconds(broker_tick_epoch: float, utc_now_epoch: float) -> int:
        """Rounds (broker_tick_time - utc_now) to the nearest 15-minute offset."""
        raw_diff = broker_tick_epoch - utc_now_epoch
        return int(round(raw_diff / 900.0) * 900)

    def normalize_series_from_offset(
        self, epoch_seconds: pd.Series, server_offset_seconds: int
    ) -> pd.Series:
        """Shifts broker-local epoch timestamps back to True UTC datetime64[ns, UTC]."""
        true_utc_epoch = epoch_seconds.astype("int64") - int(server_offset_seconds)
        return pd.to_datetime(true_utc_epoch, unit="s", utc=True)

    def normalize_dt(self, broker_naive_dt: datetime) -> datetime:
        """Interprets a naive broker datetime in broker_server_tz and returns True UTC."""
        if broker_naive_dt.tzinfo is not None:
            return broker_naive_dt.astimezone(UTC)
        return broker_naive_dt.replace(tzinfo=self.broker_tz).astimezone(UTC)


@dataclass(frozen=True)
class SessionDecision:
    allowed: bool
    session_tag: str
    reason: str


class DSTSessionFilter:
    """Evaluates whether trading is permitted at a True UTC timestamp for a given symbol."""

    @staticmethod
    def _parse_hhmm(value: str) -> time:
        hh, mm = value.split(":")
        return time(int(hh), int(mm))

    @classmethod
    def _in_time_window(cls, current: time, start: time, end: time) -> bool:
        if start <= end:
            return start <= current < end
        # Handles windows crossing midnight (e.g. 22:00 -> 01:00)
        return current >= start or current < end

    @classmethod
    def _check_blackout(cls, utc_dt: datetime, windows: list[BlackoutWindow]) -> str | None:
        for window in windows:
            local_dt = utc_dt.astimezone(ZoneInfo(window.tz))
            start_t = cls._parse_hhmm(window.start)
            end_t = cls._parse_hhmm(window.end)
            if cls._in_time_window(local_dt.time(), start_t, end_t):
                return window.reason
        return None

    def evaluate(self, utc_dt: datetime, rule: SymbolSessionRule) -> SessionDecision:
        if utc_dt.tzinfo is None:
            raise ValueError("utc_dt must be timezone-aware (True UTC)")
        utc_dt = utc_dt.astimezone(UTC)

        if not rule.is_enabled:
            return SessionDecision(False, "DISABLED", "SYMBOL_DISABLED")

        # Weekend guard (Saturday=5, Sunday=6 in UTC)
        if not rule.allow_weekend and utc_dt.weekday() >= 5:
            return SessionDecision(False, "WEEKEND", "WEEKEND_CLOSED")

        # Blackout windows (e.g. Gold daily rollover wide spread)
        blackout_reason = self._check_blackout(utc_dt, rule.blackout_windows)
        if blackout_reason is not None:
            return SessionDecision(False, "BLACKOUT", f"BLACKOUT_WINDOW:{blackout_reason}")

        # Crypto 24/7 bypasses regional forex session hours
        if rule.trade_24_7:
            return SessionDecision(True, "CRYPTO_24_7", "OK")

        active_sessions: list[str] = []
        session_flags = {
            "ASIA": rule.session_asia,
            "LONDON": rule.session_london,
            "NEW_YORK": rule.session_new_york,
        }
        for name, enabled in session_flags.items():
            if not enabled:
                continue
            tz_name, start_t, end_t = SESSION_WINDOWS[name]
            local_dt = utc_dt.astimezone(ZoneInfo(tz_name))
            # Forex regional sessions are Mon-Fri in that region's timezone
            if local_dt.weekday() < 5 and self._in_time_window(local_dt.time(), start_t, end_t):
                active_sessions.append(name)

        if active_sessions:
            return SessionDecision(True, "+".join(active_sessions), "OK")

        return SessionDecision(False, "OFF_SESSION", "OUTSIDE_SESSION")


def compute_next_reset_countdown(utc_now: datetime, reset_tz: str) -> timedelta:
    """Returns duration until next 00:00 in reset_tz (useful for Dashboard DD countdown)."""
    local_now = utc_now.astimezone(ZoneInfo(reset_tz))
    next_midnight = (local_now + timedelta(days=1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    return next_midnight - local_now
