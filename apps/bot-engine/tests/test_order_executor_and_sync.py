"""Tests for MT5OrderExecutor (PARTIAL_FAILED, magic isolation) and SupabaseBridge."""

from types import SimpleNamespace

import httpx

from tradefx_bot.core.config import BotSettings
from tradefx_bot.mt5.connector import MT5Connector
from tradefx_bot.mt5.order_executor import MT5OrderExecutor
from tradefx_bot.sync.supabase_bridge import SupabaseBridge


class _FakeMT5:
    ORDER_TYPE_BUY = 0
    ORDER_TYPE_SELL = 1
    POSITION_TYPE_BUY = 0
    POSITION_TYPE_SELL = 1
    TRADE_ACTION_DEAL = 1
    ORDER_TIME_GTC = 0

    def __init__(self) -> None:
        self.sent_requests: list[dict] = []

    def symbol_info(self, sym: str):
        return SimpleNamespace(filling_mode=2)  # IOC

    def symbol_info_tick(self, sym: str):
        return SimpleNamespace(bid=2650.0, ask=2650.2)

    def positions_get(self):
        return [
            SimpleNamespace(ticket=101, symbol="BTCUSDm", type=0, volume=0.01, magic=8801),
            SimpleNamespace(ticket=102, symbol="XAUUSDm", type=0, volume=0.01, magic=8801),
            SimpleNamespace(ticket=999, symbol="XAUUSDm", type=0, volume=0.05, magic=0),  # Manual
        ]

    def order_send(self, request: dict):
        self.sent_requests.append(request)
        if request["position"] == 101:
            return SimpleNamespace(retcode=10009, deal=501, volume=0.01, price=49250.0, comment="ok")
        return SimpleNamespace(retcode=10018, deal=0, volume=0.0, price=0.0, comment="market closed")

    def last_error(self):
        return (0, "ok")


def test_panic_close_bot_isolates_manual_and_reports_partial_failed() -> None:
    fake_mt5 = _FakeMT5()
    conn = MT5Connector(BotSettings(), mt5_module=fake_mt5)
    executor = MT5OrderExecutor(conn, magic_number=8801)

    res = executor.close_positions_batch(only_bot_magic=True)
    assert res.status == "PARTIAL_FAILED"
    assert len(res.closed_positions) == 1
    assert res.closed_positions[0]["position_id"] == 101
    assert len(res.failed_positions) == 1
    assert res.failed_positions[0]["position_id"] == 102
    assert res.failed_positions[0]["retcode"] == 10018
    # Manual trade (ticket 999, magic 0) was NEVER touched!
    assert all(req["position"] != 999 for req in fake_mt5.sent_requests)


def test_supabase_bridge_claim_and_heartbeat_with_decision_radar() -> None:
    calls: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path))
        if request.url.path.endswith("/rpc/claim_pending_commands"):
            return httpx.Response(200, json=[{"id": "cmd-1", "command_type": "PAUSE"}])
        return httpx.Response(201, json=[])

    mock_client = httpx.Client(transport=httpx.MockTransport(handler))
    bridge = SupabaseBridge("https://example.supabase.co", "service-key", client=mock_client)

    cmds = bridge.claim_pending_commands("acc-1", "inst-1")
    assert len(cmds) == 1
    assert cmds[0]["command_type"] == "PAUSE"

    bridge.upsert_heartbeat(
        account_id="acc-1",
        owner_id="owner-1",
        instance_id="inst-1",
        bot_state="RUNNING",
        mt5_connected=True,
        algo_trading_allowed=True,
        balance=10000,
        equity=10050,
        free_margin=9500,
        margin_level_pct=2010,
        floating_pnl=50,
        daily_pnl=50,
        daily_dd_used_pct=0,
        overall_dd_used_pct=0,
        open_positions_count=1,
        live_spreads={"XAUUSD": 200},
        last_eval_summary=[{"symbol": "XAUUSD", "decision": "SKIP", "reason": "SPREAD_TOO_HIGH"}],
        engine_version="0.1.0",
    )
    assert ("POST", "/rest/v1/bot_heartbeats") in calls
