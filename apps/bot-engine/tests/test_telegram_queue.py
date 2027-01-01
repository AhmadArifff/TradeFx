"""Unit tests for TelegramAlertQueue: priority ordering, dedup cooldown, disabled no-op, and 429 handling."""

import httpx

from tradefx_bot.notify.telegram_queue import AlertSeverity, TelegramAlertQueue


def test_telegram_queue_disabled_is_safe_noop() -> None:
    q = TelegramAlertQueue(enabled=False, bot_token="", chat_id="")
    assert q.enqueue(severity=AlertSeverity.CRITICAL, category="CB", message="test") is False
    ok, msg = q.send_now(AlertSeverity.INFO, "TEST", "hello")
    assert ok is False
    assert "disabled" in msg.lower()
    q.stop()


def test_telegram_queue_prioritizes_critical_and_deduplicates_within_cooldown() -> None:
    sent_payloads: list[dict] = []
    fake_now = [100.0]

    def handler(request: httpx.Request) -> httpx.Response:
        sent_payloads.append(request.read().decode("utf-8"))
        return httpx.Response(200, json={"ok": True})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    q = TelegramAlertQueue(
        enabled=True,
        bot_token="123:TEST",
        chat_id="999",
        min_interval_seconds=0.0,
        default_dedup_seconds=300.0,
        client=client,
        clock=lambda: fake_now[0],
    )

    # Enqueue INFO first, then CRITICAL, then duplicate WARN twice
    assert q.enqueue(severity=AlertSeverity.INFO, category="TRADE", message="low prio") is True
    assert q.enqueue(severity=AlertSeverity.CRITICAL, category="CB", message="high prio") is True
    assert (
        q.enqueue(
            severity=AlertSeverity.WARN,
            category="MT5_CONN",
            message="disconnected 1",
            dedup_key="mt5_down",
            cooldown_seconds=300.0,
        )
        is True
    )
    # Second duplicate within 300s must be suppressed
    assert (
        q.enqueue(
            severity=AlertSeverity.WARN,
            category="MT5_CONN",
            message="disconnected 2",
            dedup_key="mt5_down",
            cooldown_seconds=300.0,
        )
        is False
    )
    assert q.dropped_dedup_count == 1

    # Flush 3 items -> CRITICAL must be dispatched BEFORE WARN and INFO!
    assert q.flush_one() is True
    assert q.flush_one() is True
    assert q.flush_one() is True
    assert q.sent_count == 3
    assert "[CRITICAL]" in sent_payloads[0]
    assert "[WARN]" in sent_payloads[1]
    assert "[INFO]" in sent_payloads[2]

    # Advance fake clock past 300s cooldown -> dedup_key allowed again
    fake_now[0] = 450.0
    assert (
        q.enqueue(
            severity=AlertSeverity.WARN,
            category="MT5_CONN",
            message="disconnected after cooldown",
            dedup_key="mt5_down",
            cooldown_seconds=300.0,
        )
        is True
    )
    q.stop()


def test_telegram_queue_handles_http_429_without_crashing() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"ok": False, "parameters": {"retry_after": 5}})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    q = TelegramAlertQueue(
        enabled=True,
        bot_token="123:TEST",
        chat_id="999",
        client=client,
    )
    ok, msg = q.send_now(AlertSeverity.WARN, "RATE", "burst")
    assert ok is False
    assert "429" in msg
    assert q.failed_count == 1
    q.stop()
