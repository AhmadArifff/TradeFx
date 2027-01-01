"""Strictly 1-way outbound Telegram Bot API async priority queue with rate-limit & dedup cooldown."""

from __future__ import annotations

import logging
import queue
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import IntEnum

import httpx

logger = logging.getLogger("tradefx.telegram")


class AlertSeverity(IntEnum):
    """Lower numeric value = higher priority in PriorityQueue."""

    CRITICAL = 0
    WARN = 1
    INFO = 2


@dataclass(order=True)
class QueuedAlert:
    priority: int
    seq: int
    category: str = field(compare=False)
    message: str = field(compare=False)
    dedup_key: str | None = field(default=None, compare=False)


class TelegramAlertQueue:
    """Non-blocking background alert dispatcher that never stalls live order execution."""

    def __init__(
        self,
        *,
        enabled: bool,
        bot_token: str,
        chat_id: str,
        min_interval_seconds: float = 1.05,
        max_per_minute: int = 18,
        default_dedup_seconds: float = 300.0,
        client: httpx.Client | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.enabled = bool(enabled and bot_token.strip() and chat_id.strip())
        self.bot_token = bot_token.strip()
        self.chat_id = chat_id.strip()
        self.min_interval_seconds = min_interval_seconds
        self.max_per_minute = max_per_minute
        self.default_dedup_seconds = default_dedup_seconds
        self._clock = clock or time.monotonic
        self._owns_client = client is None
        self._client = client or httpx.Client(timeout=10.0)

        self._queue: queue.PriorityQueue[QueuedAlert] = queue.PriorityQueue(maxsize=200)
        self._seq = 0
        self._lock = threading.Lock()
        self._dedup_until: dict[str, float] = {}
        self._sent_timestamps: deque[float] = deque()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

        self.sent_count = 0
        self.dropped_dedup_count = 0
        self.failed_count = 0

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run_loop, name="tradefx-telegram-queue", daemon=True
        )
        self._thread.start()

    def stop(self, timeout: float = 3.0) -> None:
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=timeout)
        if self._owns_client:
            self._client.close()

    def enqueue(
        self,
        *,
        severity: AlertSeverity,
        category: str,
        message: str,
        dedup_key: str | None = None,
        cooldown_seconds: float | None = None,
    ) -> bool:
        """Queues an alert without blocking. Returns False if suppressed by dedup or disabled."""
        if not self.enabled:
            return False

        now = self._clock()
        with self._lock:
            if dedup_key:
                expiry = self._dedup_until.get(dedup_key, 0.0)
                if now < expiry:
                    self.dropped_dedup_count += 1
                    return False
                cd = (
                    cooldown_seconds
                    if cooldown_seconds is not None
                    else self.default_dedup_seconds
                )
                self._dedup_until[dedup_key] = now + cd

            self._seq += 1
            item = QueuedAlert(
                priority=int(severity),
                seq=self._seq,
                category=category,
                message=message,
                dedup_key=dedup_key,
            )
            try:
                self._queue.put_nowait(item)
                return True
            except queue.Full:
                logger.warning("Telegram queue full; dropping %s alert", category)
                return False

    def _wait_rate_limit(self) -> None:
        while not self._stop_event.is_set():
            now = self._clock()
            while self._sent_timestamps and (now - self._sent_timestamps[0]) >= 60.0:
                self._sent_timestamps.popleft()

            wait_sec = 0.0
            if self._sent_timestamps:
                since_last = now - self._sent_timestamps[-1]
                if since_last < self.min_interval_seconds:
                    wait_sec = max(wait_sec, self.min_interval_seconds - since_last)
            if len(self._sent_timestamps) >= self.max_per_minute:
                oldest_clear = 60.0 - (now - self._sent_timestamps[0])
                wait_sec = max(wait_sec, oldest_clear)

            if wait_sec <= 0:
                return
            self._stop_event.wait(min(wait_sec, 1.0))

    def send_now(self, severity: AlertSeverity, category: str, message: str) -> tuple[bool, str]:
        """Synchronous single-shot send (used by background worker and `tradefx test-telegram`)."""
        if not self.enabled:
            return False, "Telegram disabled or token/chat_id missing"

        badge = {
            AlertSeverity.CRITICAL: "[CRITICAL]",
            AlertSeverity.WARN: "[WARN]",
            AlertSeverity.INFO: "[INFO]",
        }[severity]
        text = f"{badge} TradeFX | {category}\n{message}"
        url = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"
        try:
            resp = self._client.post(
                url,
                json={
                    "chat_id": self.chat_id,
                    "text": text[:4000],
                    "disable_web_page_preview": True,
                },
            )
            if resp.status_code == 429:
                retry_after = 3
                try:
                    retry_after = int(resp.json().get("parameters", {}).get("retry_after", 3))
                except (ValueError, KeyError, TypeError):
                    retry_after = 3
                self.failed_count += 1
                return False, f"HTTP 429 rate limited (retry_after={retry_after}s)"
            resp.raise_for_status()
            self.sent_count += 1
            self._sent_timestamps.append(self._clock())
            return True, "OK"
        except httpx.HTTPError as exc:
            self.failed_count += 1
            logger.warning("Telegram send failed (%s): %s", category, exc)
            return False, str(exc)

    def flush_one(self, timeout: float = 0.2) -> bool:
        """Processes a single queued item (helpful for deterministic unit tests)."""
        try:
            item = self._queue.get(timeout=timeout)
        except queue.Empty:
            return False
        try:
            self._wait_rate_limit()
            self.send_now(AlertSeverity(item.priority), item.category, item.message)
            return True
        finally:
            self._queue.task_done()

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            self.flush_one(timeout=0.3)
