"""Zero-cost High-Impact USD Economic News Filter (CPI / NFP / FOMC) with local cache."""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

logger = logging.getLogger("tradefx.news")

DEFAULT_CALENDAR_URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"


@dataclass(frozen=True)
class EconomicEvent:
    title: str
    country: str
    impact: str
    event_time_utc: datetime


@dataclass(frozen=True)
class NewsDecision:
    blocked: bool
    reason: str
    event: EconomicEvent | None = None


def parse_calendar_events(raw_items: list[dict[str, Any]]) -> list[EconomicEvent]:
    """Parses ForexFactory/FairEconomy weekly JSON items into True-UTC EconomicEvents."""
    events: list[EconomicEvent] = []
    for item in raw_items:
        raw_date = str(item.get("date") or "").strip()
        if not raw_date:
            continue
        try:
            dt = datetime.fromisoformat(raw_date)
            dt_utc = dt.astimezone(UTC) if dt.tzinfo else dt.replace(tzinfo=UTC)
        except ValueError:
            continue
        events.append(
            EconomicEvent(
                title=str(item.get("title") or "Economic Event").strip(),
                country=str(item.get("country") or "").strip().upper(),
                impact=str(item.get("impact") or "").strip().title(),
                event_time_utc=dt_utc,
            )
        )
    events.sort(key=lambda e: e.event_time_utc)
    return events


class HighImpactNewsFilter:
    """Blocks new entries around high-impact USD news (CPI/NFP/FOMC) using free cached JSON."""

    def __init__(
        self,
        *,
        enabled: bool = True,
        before_minutes: int = 30,
        after_minutes: int = 30,
        currencies: tuple[str, ...] = ("USD",),
        apply_to_symbols: tuple[str, ...] = ("XAUUSD",),
        cache_path: Path | None = None,
        cache_ttl_seconds: float = 14_400.0,
        feed_url: str = DEFAULT_CALENDAR_URL,
        client: httpx.Client | None = None,
        events: list[EconomicEvent] | None = None,
    ) -> None:
        self.enabled = enabled
        self.before_minutes = before_minutes
        self.after_minutes = after_minutes
        self.currencies = tuple(c.upper() for c in currencies)
        self.apply_to_symbols = tuple(s.upper() for s in apply_to_symbols)
        self.cache_path = cache_path
        self.cache_ttl_seconds = cache_ttl_seconds
        self.feed_url = feed_url
        self._client = client
        self._events: list[EconomicEvent] = list(events) if events is not None else []
        self._last_refresh_epoch: float = time.time() if events is not None else 0.0

    def _load_disk_cache(self) -> list[EconomicEvent] | None:
        if not self.cache_path or not self.cache_path.exists():
            return None
        try:
            age = time.time() - self.cache_path.stat().st_mtime
            if age > self.cache_ttl_seconds:
                return None
            raw = json.loads(self.cache_path.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                return parse_calendar_events(raw)
        except (OSError, ValueError):
            return None
        return None

    def _save_disk_cache(self, raw_items: list[dict[str, Any]]) -> None:
        if not self.cache_path:
            return
        try:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            self.cache_path.write_text(json.dumps(raw_items), encoding="utf-8")
        except OSError:
            logger.warning("Could not write news cache to %s", self.cache_path)

    def refresh_if_stale(self, *, force: bool = False) -> list[EconomicEvent]:
        if not self.enabled:
            return []
        now = time.time()
        if not force and self._events and (now - self._last_refresh_epoch) < self.cache_ttl_seconds:
            return self._events

        if not force:
            cached = self._load_disk_cache()
            if cached is not None:
                self._events = cached
                self._last_refresh_epoch = now
                return self._events

        owns_client = self._client is None
        client = self._client or httpx.Client(timeout=10.0)
        try:
            resp = client.get(
                self.feed_url,
                headers={"User-Agent": "TradeFX-Bot/1.2 (+https://github.com/AhmadArifff/TradeFx)"},
            )
            resp.raise_for_status()
            raw = resp.json()
            if isinstance(raw, list):
                self._save_disk_cache(raw)
                self._events = parse_calendar_events(raw)
                self._last_refresh_epoch = now
        except (httpx.HTTPError, ValueError) as exc:
            # Fail-open safely on free feed network outage so bot does not permanently freeze
            logger.warning("News calendar refresh failed (continuing with last cache): %s", exc)
            self._last_refresh_epoch = now - (self.cache_ttl_seconds - 900.0)
        finally:
            if owns_client:
                client.close()
        return self._events

    def high_impact_events(self) -> list[EconomicEvent]:
        return [
            e
            for e in self._events
            if e.impact == "High" and e.country in self.currencies
        ]

    def evaluate(self, utc_now: datetime, canonical_symbol: str) -> NewsDecision:
        if not self.enabled:
            return NewsDecision(False, "NEWS_FILTER_DISABLED")
        if canonical_symbol.upper() not in self.apply_to_symbols:
            return NewsDecision(False, "SYMBOL_EXEMPT")

        if utc_now.tzinfo is None:
            raise ValueError("utc_now must be timezone-aware (True UTC)")
        now_utc = utc_now.astimezone(UTC)

        before_delta = timedelta(minutes=self.before_minutes)
        after_delta = timedelta(minutes=self.after_minutes)

        for ev in self.high_impact_events():
            start_block = ev.event_time_utc - before_delta
            end_block = ev.event_time_utc + after_delta
            if start_block <= now_utc <= end_block:
                return NewsDecision(
                    blocked=True,
                    reason=f"HIGH_IMPACT_NEWS:{ev.country}:{ev.title}",
                    event=ev,
                )
        return NewsDecision(False, "OK")
