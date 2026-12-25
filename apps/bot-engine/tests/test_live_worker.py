"""Unit tests for LiveBotWorker: Command Bus, Swap-Free Auto-Close, and 2-Tier CB."""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock

from tradefx_bot.core.config import BotSettings, SymbolSessionRule
from tradefx_bot.mt5.connector import MT5_MARGIN_MODE_RETAIL_HEDGING, AccountSnapshot
from tradefx_bot.sync.worker import LiveBotWorker, is_past_swap_cutoff


def _make_worker(equity: float = 10_000.0, positions: list | None = None):
    settings = BotSettings(mt5_login=416738842, mt5_server="Exness-MT5Trial14")
    fake_mt5 = SimpleNamespace(
        ORDER_TYPE_BUY=0,
        ORDER_TYPE_SELL=1,
        POSITION_TYPE_BUY=0,
        POSITION_TYPE_SELL=1,
        TRADE_ACTION_DEAL=1,
        ORDER_TIME_GTC=0,
        positions_get=lambda: positions or [],
        symbol_info=lambda sym: SimpleNamespace(filling_mode=2, spread=200),
        symbol_info_tick=lambda sym: SimpleNamespace(bid=49250.0, ask=49256.0),
        order_send=lambda req: SimpleNamespace(retcode=10009, deal=777, volume=0.01, price=49250.0, comment="ok"),
        last_error=lambda: (0, "ok"),
    )
    conn = MagicMock()
    conn._get_mt5.return_value = fake_mt5
    conn.get_account_snapshot.return_value = AccountSnapshot(
        login=416738842,
        server="Exness-MT5Trial14",
        currency="USD",
        balance=10_000.0,
        equity=equity,
        margin=0.0,
        free_margin=equity,
        margin_level=None,
        leverage=100,
        margin_mode=MT5_MARGIN_MODE_RETAIL_HEDGING,
        trade_allowed_terminal=True,
        trade_expert_account=True,
        algo_trading_allowed=True,
    )

    bridge = MagicMock()
    worker = LiveBotWorker(settings=settings, connector=conn, bridge=bridge)
    worker.account_id = "acc-1"
    worker.owner_id = "owner-1"
    worker.initial_balance = 10_000.0
    worker.high_water_mark = 10_000.0
    worker.daily_start_balance = 10_000.0
    worker.daily_start_equity = 10_000.0
    worker.bot_state = "RUNNING"
    return worker, bridge


def test_swap_cutoff_detection_and_auto_close_btc() -> None:
    assert is_past_swap_cutoff(datetime(2026, 12, 25, 23, 44, tzinfo=UTC), "23:45") is False
    assert is_past_swap_cutoff(datetime(2026, 12, 25, 23, 45, tzinfo=UTC), "23:45") is True

    btc_pos = SimpleNamespace(
        ticket=555, symbol="BTCUSDm", type=0, volume=0.01, magic=8801, price_open=49000.0, sl=0.0, tp=0.0, swap=0.0, profit=5.0, time=1766690000
    )
    worker, _ = _make_worker(positions=[btc_pos])
    worker.symbol_rules["BTCUSD"] = SymbolSessionRule(
        canonical_symbol="BTCUSD",
        broker_symbol="BTCUSDm",
        max_spread_points=1500,
        max_deviation_points=500,
        trade_24_7=True,
        allow_weekend=True,
        auto_close_before_swap=True,
        swap_close_utc_hhmm="23:45",
    )
    worker.check_circuit_breaker_and_swap_guard(datetime(2026, 12, 25, 23, 46, tzinfo=UTC))
    assert any(ev["decision"] == "SWAP_CLOSE" for ev in worker.eval_radar)


def test_worker_handles_pause_start_and_hard_cb_liquidation() -> None:
    worker, bridge = _make_worker(equity=9_710.0)  # -2.9% daily loss -> triggers 2.7% HARD CLOSE!
    worker.check_circuit_breaker_and_swap_guard(datetime(2026, 12, 25, 10, 0, tzinfo=UTC))
    assert worker.bot_state == "CIRCUIT_BREAKER_TRIPPED"
    assert worker.circuit_breaker_tripped is True
    bridge.insert_alert_log.assert_called_once()

    # START must be rejected while CB is active
    bridge.claim_pending_commands.return_value = [{"id": "c1", "command_type": "START", "payload": {}}]
    worker.process_commands()
    bridge.complete_command.assert_called_with(
        "c1", status="FAILED", result_message="Circuit breaker active; send RESET_CB first"
    )

    # RESET_CB clears CB safely into PAUSED state
    bridge.claim_pending_commands.return_value = [{"id": "c2", "command_type": "RESET_CB", "payload": {}}]
    worker.process_commands()
    assert worker.circuit_breaker_tripped is False
    assert worker.bot_state == "PAUSED"
