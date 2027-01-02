"""Live Bot Daemon Worker: Preflight, Command Bus, Heartbeat, Decision Radar, Swap Guard & Execution."""

from __future__ import annotations

import logging
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from pydantic import ValidationError

from tradefx_bot.core.config import (
    ALL_TIMEFRAMES,
    BotSettings,
    RiskConfig,
    SnRStrategyParams,
    SymbolSessionRule,
)
from tradefx_bot.mt5.connector import MT5Connector
from tradefx_bot.mt5.order_executor import MT5OrderExecutor
from tradefx_bot.notify.telegram_queue import AlertSeverity, TelegramAlertQueue
from tradefx_bot.risk.entry_scorer import score_entry_setup
from tradefx_bot.risk.risk_manager import CircuitBreakerLevel, PortfolioState, RiskManager
from tradefx_bot.sessions.news_filter import HighImpactNewsFilter
from tradefx_bot.sessions.utc_and_session import DSTSessionFilter
from tradefx_bot.strategies.base import BaseStrategy, SignalAction
from tradefx_bot.strategies.factory import build_strategy
from tradefx_bot.strategies.snr_multi_tf import SnRMultiTFStrategy
from tradefx_bot.strategies.utils import compute_atr
from tradefx_bot.strategies.visual_snapshot import build_market_analysis_snapshot
from tradefx_bot.sync.reconciler import (
    aggregate_closed_deals,
    midnight_utc_window,
    reconstruct_daily_start_balance,
)
from tradefx_bot.sync.supabase_bridge import SupabaseBridge

logger = logging.getLogger("tradefx.worker")


def is_past_swap_cutoff(utc_now: datetime, hhmm: str) -> bool:
    hh, mm = hhmm.split(":")
    cutoff_minutes = int(hh) * 60 + int(mm)
    now_minutes = utc_now.hour * 60 + utc_now.minute
    return now_minutes >= cutoff_minutes


class LiveBotWorker:
    """Coordinates MT5Connector, 8-Gate RiskManager, SnRStrategy, and Supabase Command Bus."""

    def __init__(
        self,
        *,
        settings: BotSettings,
        connector: MT5Connector,
        bridge: SupabaseBridge,
        notifier: TelegramAlertQueue | None = None,
    ) -> None:
        self.settings = settings
        self.connector = connector
        self.bridge = bridge
        self.notifier = notifier or TelegramAlertQueue(
            enabled=settings.telegram_enabled,
            bot_token=settings.telegram_bot_token,
            chat_id=settings.telegram_chat_id,
        )
        self.instance_id = str(uuid.uuid4())
        self.bot_state = "BOOTING"

        self.account_id = ""
        self.owner_id = ""
        self.magic_number = settings.mt5_magic_number
        self.initial_balance = 0.0
        self.account_currency = settings.mt5_account_currency
        self.daily_reset_tz = settings.daily_reset_tz
        self.safe_boot_paused = True

        self.high_water_mark = 0.0
        self.daily_start_balance = 0.0
        self.daily_start_equity = 0.0
        self.daily_reset_date = ""
        self.last_processed_bars: dict[str, str] = {}
        self.used_zone_counts: dict[str, int] = {}
        self._reconciled_closed_ids: set[int] = set()
        self._position_signal_meta: dict[int, dict[str, Any]] = {}

        self.risk_config = RiskConfig(est_commission_per_lot=settings.est_commission_per_lot)
        self.news_filter = HighImpactNewsFilter(
            enabled=settings.news_filter_enabled,
            before_minutes=settings.news_before_minutes,
            after_minutes=settings.news_after_minutes,
            cache_path=settings.data_dir / "news_cache.json",
        )
        self.risk_manager = RiskManager(
            self.risk_config, DSTSessionFilter(), news_filter=self.news_filter
        )
        self.strategy: BaseStrategy = SnRMultiTFStrategy(SnRStrategyParams())
        self.auto_be_rr: float | None = None
        self.min_entry_score: int = 0
        self.symbol_rules: dict[str, SymbolSessionRule] = settings.default_symbol_rules()
        self.circuit_breaker_tripped = False
        self.server_offset_seconds = 0

        self.eval_radar: list[dict[str, Any]] = []
        self._last_heartbeat_ts = 0.0
        self._last_snapshot_ts = 0.0
        self._last_chart_sync_ts = 0.0
        self._last_full_chart_sync_ts = 0.0
        self.executor = MT5OrderExecutor(connector, magic_number=self.magic_number)

    def _emit_alert(
        self,
        *,
        severity: AlertSeverity,
        category: str,
        message: str,
        dedup_key: str | None = None,
        cooldown_seconds: float | None = None,
        persist_db: bool = True,
    ) -> None:
        self.notifier.enqueue(
            severity=severity,
            category=category,
            message=message,
            dedup_key=dedup_key,
            cooldown_seconds=cooldown_seconds,
        )
        if persist_db and self.account_id and self.owner_id:
            try:
                self.bridge.insert_alert_log(
                    account_id=self.account_id,
                    owner_id=self.owner_id,
                    severity=severity.name,
                    category=category,
                    message=message,
                    dedup_key=dedup_key,
                )
            except (httpx.HTTPError, RuntimeError):
                logger.warning("Failed to persist alert_log for %s", category)

    def _record_radar(self, symbol: str, decision: str, reason: str) -> None:
        self.eval_radar.append(
            {
                "time_utc": datetime.now(UTC).strftime("%H:%M:%S"),
                "symbol": symbol,
                "decision": decision,
                "reason": reason,
            }
        )
        if len(self.eval_radar) > 10:
            self.eval_radar = self.eval_radar[-10:]

    def load_cloud_config(self) -> tuple[bool, str]:
        cfg = self.bridge.fetch_bot_config(self.account_id)
        if not cfg:
            return False, "No bot_configs row found in Supabase"
        try:
            params_raw = dict(cfg.get("strategy_params") or {})
            raw_open_cap = params_raw.get("max_total_open_risk_pct")
            max_open_risk_pct = (
                float(raw_open_cap)
                if raw_open_cap is not None and float(raw_open_cap) > 0
                else float(cfg["max_daily_loss_pct"])
            )
            new_risk = RiskConfig(
                sizing_mode=cfg["sizing_mode"],
                risk_per_trade_pct=float(cfg["risk_per_trade_pct"]),
                fixed_lot_size=float(cfg["fixed_lot_size"]),
                daily_dd_soft_pause_pct=float(cfg["daily_dd_soft_pause_pct"]),
                daily_dd_hard_close_pct=float(cfg["daily_dd_hard_close_pct"]),
                max_daily_loss_pct=float(cfg["max_daily_loss_pct"]),
                max_overall_dd_pct=float(cfg["max_overall_dd_pct"]),
                auto_close_on_daily_cb=bool(cfg["auto_close_on_daily_cb"]),
                auto_close_on_overall_cb=bool(cfg["auto_close_on_overall_cb"]),
                max_open_positions=int(cfg["max_open_positions"]),
                max_positions_per_symbol=int(cfg["max_positions_per_symbol"]),
                max_total_open_risk_pct=max_open_risk_pct,
                min_rr_ratio=float(cfg["min_rr_ratio"]),
                max_margin_usage_pct=float(cfg["max_margin_usage_pct"]),
                min_margin_level_pct=float(cfg["min_margin_level_pct"]),
                est_commission_per_lot=float(cfg.get("est_commission_per_lot", 0.0)),
            )
            strategy_code = str(cfg.get("strategy_code") or "SNR_MULTI_TF_V1")
            raw_be = params_raw.get("auto_be_rr")
            new_auto_be = float(raw_be) if raw_be is not None and float(raw_be) > 0 else None
            raw_min_score = params_raw.get("min_entry_score")
            new_min_score = max(0, min(100, int(raw_min_score))) if raw_min_score is not None else 0
            new_strategy = build_strategy(strategy_code, params_raw)
        except (ValidationError, KeyError, ValueError) as exc:
            return False, f"Invalid config rejected (keeping previous valid config): {exc}"

        self.risk_config = new_risk
        self.risk_manager = RiskManager(
            new_risk, DSTSessionFilter(), news_filter=self.news_filter
        )
        self.strategy = new_strategy
        self.auto_be_rr = new_auto_be
        self.min_entry_score = new_min_score
        self.circuit_breaker_tripped = bool(cfg.get("circuit_breaker_tripped", False))

        rules_rows = self.bridge.fetch_symbol_rules(self.account_id)
        if rules_rows:
            loaded: dict[str, SymbolSessionRule] = {}
            for r in rules_rows:
                rule = SymbolSessionRule(
                    canonical_symbol=r["canonical_symbol"],
                    broker_symbol=r["broker_symbol"],
                    is_enabled=bool(r["is_enabled"]),
                    max_spread_points=int(r["max_spread_points"]),
                    max_deviation_points=int(r["max_deviation_points"]),
                    trade_24_7=bool(r["trade_24_7"]),
                    allow_weekend=bool(r["allow_weekend"]),
                    session_asia=bool(r["session_asia"]),
                    session_london=bool(r["session_london"]),
                    session_new_york=bool(r["session_new_york"]),
                    blackout_windows=r.get("blackout_windows") or [],
                    auto_close_before_swap=bool(r.get("auto_close_before_swap", False)),
                    swap_close_utc_hhmm=str(r.get("swap_close_utc_hhmm", "23:45")),
                )
                loaded[rule.canonical_symbol] = rule
            self.symbol_rules = loaded

        return True, f"Loaded config v{cfg.get('config_version', 1)} ({len(self.symbol_rules)} symbols)"

    def preflight_reconcile(self) -> bool:
        """Mandatory PREFLIGHT_RECONCILE gate before entering PAUSED or RUNNING."""
        self.bot_state = "PREFLIGHT_RECONCILE"
        report = self.connector.run_preflight()
        if not report.ok or report.account is None:
            self.bot_state = "ERROR_RECONNECT"
            logger.error("Preflight failed: %s", report.errors)
            return False

        self.server_offset_seconds = report.server_offset_seconds
        acc = report.account

        cloud_acc = self.bridge.find_account(
            account_id=self.settings.tradefx_account_id,
            mt5_login=acc.login,
            mt5_server=acc.server,
        )
        if not cloud_acc:
            self.bot_state = "ERROR_RECONNECT"
            logger.error(
                "No trading_accounts row in Supabase for login=%s server=%s. "
                "Open Web Dashboard and click 'Setup Cepat Exness Demo' first.",
                acc.login,
                acc.server,
            )
            return False

        self.account_id = str(cloud_acc["id"])
        self.owner_id = str(cloud_acc["owner_id"])
        self.magic_number = int(cloud_acc["magic_number"])
        self.initial_balance = float(cloud_acc["initial_balance"])
        self.account_currency = str(cloud_acc.get("account_currency") or acc.currency)
        self.daily_reset_tz = str(cloud_acc.get("daily_reset_tz") or self.settings.daily_reset_tz)
        self.safe_boot_paused = bool(cloud_acc.get("safe_boot_paused", True))
        self.executor = MT5OrderExecutor(self.connector, magic_number=self.magic_number)

        ok, msg = self.load_cloud_config()
        if not ok:
            logger.error("Config load failed: %s", msg)
            self.bot_state = "PAUSED"
            return False

        # Reconcile or initialize account_runtime_state with Midnight Downtime Recovery
        utc_now = datetime.now(UTC)
        today_str = utc_now.strftime("%Y-%m-%d")
        rt = self.bridge.fetch_runtime_state(self.account_id)
        if rt:
            self.high_water_mark = max(float(rt["high_water_mark"]), acc.equity)
            self.daily_reset_date = str(rt["daily_reset_date"])
            self.last_processed_bars = dict(rt.get("last_processed_bars") or {})
            if self.daily_reset_date == today_str:
                self.daily_start_balance = float(rt["daily_start_balance"])
                self.daily_start_equity = float(rt["daily_start_equity"])
            else:
                self.daily_reset_date = today_str
                mt5 = self.connector._get_mt5()
                start_utc, end_utc = midnight_utc_window(utc_now, self.daily_reset_tz)
                deals_today = list(
                    mt5.history_deals_get(
                        start_utc + timedelta(seconds=self.server_offset_seconds),
                        end_utc + timedelta(seconds=self.server_offset_seconds),
                    )
                    or []
                )
                reconstructed = reconstruct_daily_start_balance(
                    current_balance=acc.balance,
                    deals_since_midnight=deals_today,
                )
                self.daily_start_balance = reconstructed
                self.daily_start_equity = max(reconstructed, acc.equity)
        else:
            self.high_water_mark = max(self.initial_balance, acc.equity)
            self.daily_reset_date = today_str
            self.daily_start_balance = acc.balance
            self.daily_start_equity = acc.equity

        self._persist_runtime_state()
        self.reconcile_closed_trades(lookback_days=7)

        # Decide initial operational state (honors circuit_breaker and safe_boot_paused)
        cfg = self.bridge.fetch_bot_config(self.account_id) or {}
        if self.circuit_breaker_tripped:
            self.bot_state = "CIRCUIT_BREAKER_TRIPPED"
        elif self.safe_boot_paused or not bool(cfg.get("is_running", False)):
            self.bot_state = "PAUSED"
        else:
            self.bot_state = "RUNNING"

        self.push_heartbeat(force=True)
        self.sync_market_analysis_snapshots(force=True)
        return True

    def _persist_runtime_state(self) -> None:
        self.bridge.upsert_runtime_state(
            {
                "account_id": self.account_id,
                "owner_id": self.owner_id,
                "high_water_mark": round(self.high_water_mark, 2),
                "daily_start_balance": round(self.daily_start_balance, 2),
                "daily_start_equity": round(self.daily_start_equity, 2),
                "daily_reset_date": self.daily_reset_date,
                "last_processed_bars": self.last_processed_bars,
            }
        )

    def _build_portfolio(self) -> tuple[PortfolioState, dict[str, int], list[Any]]:
        acc = self.connector.get_account_snapshot()
        mt5 = self.connector._get_mt5()
        positions = list(mt5.positions_get() or [])
        bot_positions = [p for p in positions if int(p.magic) == self.magic_number]
        floating_swap = sum(float(getattr(p, "swap", 0.0)) for p in positions)
        est_exit_comm = sum(
            float(getattr(p, "volume", 0.0)) * self.risk_config.est_commission_per_lot
            for p in positions
        )
        open_risk_total = 0.0
        for p in bot_positions:
            p_sl = float(getattr(p, "sl", 0.0))
            if p_sl > 0:
                try:
                    p_side = "BUY" if int(p.type) == 0 else "SELL"
                    loss_if_sl = self.connector.calc_profit(
                        p_side, str(p.symbol), float(p.volume), float(p.price_open), p_sl
                    )
                    if isinstance(loss_if_sl, (int, float)) and loss_if_sl < 0:
                        open_risk_total += abs(float(loss_if_sl))
                except (RuntimeError, ValueError, TypeError):
                    pass

        self.high_water_mark = max(self.high_water_mark, acc.equity)
        portfolio = PortfolioState(
            balance=acc.balance,
            equity=acc.equity,
            free_margin=acc.free_margin,
            margin_used=acc.margin,
            initial_balance=self.initial_balance,
            high_water_mark=self.high_water_mark,
            daily_start_balance=self.daily_start_balance,
            daily_start_equity=self.daily_start_equity,
            floating_swap=floating_swap,
            estimated_open_exit_commission=est_exit_comm,
            open_positions_total=len(bot_positions),
            open_positions_for_symbol=0,
            open_positions_risk_amount=round(open_risk_total, 2),
            is_running=self.bot_state == "RUNNING",
            circuit_breaker_tripped=self.circuit_breaker_tripped,
            algo_trading_allowed=acc.algo_trading_allowed,
            margin_mode=acc.margin_mode,
        )

        live_spreads: dict[str, int] = {}
        for canonical, rule in self.symbol_rules.items():
            info = mt5.symbol_info(rule.broker_symbol)
            if info is not None:
                live_spreads[canonical] = int(info.spread)

        return portfolio, live_spreads, bot_positions

    def sync_open_positions_to_db(self, bot_positions: list[Any]) -> None:
        if not bot_positions:
            return
        broker_to_canonical = {r.broker_symbol: c for c, r in self.symbol_rules.items()}
        rows: list[dict[str, Any]] = []
        for p in bot_positions:
            b_sym = str(p.symbol)
            rows.append(
                {
                    "account_id": self.account_id,
                    "owner_id": self.owner_id,
                    "mt5_position_id": int(p.ticket),
                    "magic_number": int(p.magic),
                    "canonical_symbol": broker_to_canonical.get(b_sym, b_sym),
                    "broker_symbol": b_sym,
                    "side": "BUY" if int(p.type) == 0 else "SELL",
                    "requested_volume": float(p.volume),
                    "filled_volume": float(p.volume),
                    "open_price": float(p.price_open),
                    "stop_loss": float(p.sl) if float(p.sl) > 0 else None,
                    "take_profit": float(p.tp) if float(p.tp) > 0 else None,
                    "swap": float(getattr(p, "swap", 0.0)),
                    "net_profit": float(getattr(p, "profit", 0.0)) + float(getattr(p, "swap", 0.0)),
                    "status": "OPEN",
                    "strategy_code": self.strategy.code,
                    "signal_metadata": self._position_signal_meta.get(int(p.ticket), {}),
                    "opened_at": datetime.fromtimestamp(int(p.time), tz=UTC).isoformat(),
                }
            )
        self.bridge.upsert_trades(rows)

    def reconcile_closed_trades(self, *, lookback_days: int = 3) -> int:
        """Syncs MT5 history deals (SL/TP/Manual/Panic closes) to Supabase trades table."""
        mt5 = self.connector._get_mt5()
        utc_now = datetime.now(UTC)
        from_dt = utc_now - timedelta(days=lookback_days) + timedelta(
            seconds=self.server_offset_seconds
        )
        to_dt = utc_now + timedelta(hours=1, seconds=self.server_offset_seconds)
        deals = list(mt5.history_deals_get(from_dt, to_dt) or [])
        if not deals:
            return 0

        broker_to_canonical = {r.broker_symbol: c for c, r in self.symbol_rules.items()}
        reconciled = aggregate_closed_deals(
            deals,
            magic_number=self.magic_number,
            broker_to_canonical=broker_to_canonical,
            server_offset_seconds=self.server_offset_seconds,
        )
        new_closed = [t for t in reconciled if t.mt5_position_id not in self._reconciled_closed_ids]
        if not new_closed:
            return 0

        rows: list[dict[str, Any]] = []
        for t in new_closed:
            rows.append(
                {
                    "account_id": self.account_id,
                    "owner_id": self.owner_id,
                    "mt5_position_id": t.mt5_position_id,
                    "entry_deal_ticket": t.entry_deal_ticket,
                    "magic_number": t.magic_number,
                    "canonical_symbol": t.canonical_symbol,
                    "broker_symbol": t.broker_symbol,
                    "side": t.side,
                    "requested_volume": t.filled_volume,
                    "filled_volume": t.filled_volume,
                    "open_price": t.open_price,
                    "close_price": t.close_price,
                    "commission": t.commission,
                    "swap": t.swap,
                    "net_profit": t.net_profit,
                    "status": "CLOSED",
                    "mt5_close_reason_code": t.mt5_close_reason_code,
                    "close_reason": t.close_reason,
                    "close_deals_json": t.close_deals_json,
                    "strategy_code": self.strategy.code,
                    "opened_at": t.opened_at,
                    "closed_at": t.closed_at,
                }
            )
            if t.swap != 0:
                self._emit_alert(
                    severity=AlertSeverity.WARN,
                    category="SWAP_DETECTED",
                    message=(
                        f"Closed trade #{t.mt5_position_id} ({t.canonical_symbol}) had swap={t.swap}. "
                        "Verify Swap-Free status or enable auto_close_before_swap."
                    ),
                    dedup_key=f"swap_{t.mt5_position_id}",
                )
            self._emit_alert(
                severity=AlertSeverity.INFO,
                category="TRADE_CLOSED",
                message=(
                    f"{t.canonical_symbol} {t.side} {t.filled_volume} lot | "
                    f"Net={t.net_profit:+.2f} | Reason={t.close_reason}"
                ),
                dedup_key=f"closed_{t.mt5_position_id}",
                persist_db=False,
            )

        self.bridge.upsert_trades(rows)
        for t in new_closed:
            self._reconciled_closed_ids.add(t.mt5_position_id)
        return len(new_closed)

    def push_heartbeat(self, *, force: bool = False) -> None:
        now_mono = time.monotonic()
        interval = 15.0 if self.bot_state == "RUNNING" else 30.0
        if not force and (now_mono - self._last_heartbeat_ts) < interval:
            return

        portfolio, live_spreads, bot_positions = self._build_portfolio()
        dd = self.risk_manager.evaluate_drawdown(portfolio)
        daily_pnl = portfolio.true_equity - self.daily_start_equity
        margin_level = (
            (portfolio.equity / portfolio.margin_used) * 100.0 if portfolio.margin_used > 0 else None
        )

        if bot_positions:
            self.sync_open_positions_to_db(bot_positions)

        self.bridge.upsert_heartbeat(
            account_id=self.account_id,
            owner_id=self.owner_id,
            instance_id=self.instance_id,
            bot_state=self.bot_state,
            mt5_connected=True,
            algo_trading_allowed=portfolio.algo_trading_allowed,
            balance=portfolio.balance,
            equity=portfolio.equity,
            free_margin=portfolio.free_margin,
            margin_level_pct=margin_level,
            floating_pnl=portfolio.true_equity - portfolio.balance,
            daily_pnl=daily_pnl,
            daily_dd_used_pct=dd.daily_dd_pct,
            overall_dd_used_pct=dd.overall_dd_pct,
            open_positions_count=len(bot_positions),
            live_spreads=live_spreads,
            last_eval_summary=self.eval_radar,
            engine_version=self.settings.engine_version,
        )
        self._last_heartbeat_ts = now_mono
        if not portfolio.algo_trading_allowed:
            self._emit_alert(
                severity=AlertSeverity.CRITICAL,
                category="ALGO_DISABLED",
                message="MT5 Algo Trading is OFF (would trigger retcode 10027). Enable it in MT5!",
                dedup_key="algo_disabled_10027",
                cooldown_seconds=900.0,
            )

        if force or (now_mono - self._last_snapshot_ts) >= 900.0:
            self.bridge.insert_equity_snapshot(
                account_id=self.account_id,
                owner_id=self.owner_id,
                balance=portfolio.balance,
                equity=portfolio.equity,
                daily_pnl=daily_pnl,
            )
            self._last_snapshot_ts = now_mono

    def process_commands(self) -> int:
        cmds = self.bridge.claim_pending_commands(self.account_id, self.instance_id)
        for cmd in cmds:
            cmd_id = str(cmd["id"])
            ctype = str(cmd["command_type"])
            payload = cmd.get("payload") or {}
            logger.info("Processing command %s (%s)", ctype, cmd_id)

            if ctype == "START":
                if self.circuit_breaker_tripped:
                    self.bridge.complete_command(
                        cmd_id, status="FAILED", result_message="Circuit breaker active; send RESET_CB first"
                    )
                    continue
                self.bot_state = "RUNNING"
                self.bridge.update_bot_config_state(self.account_id, is_running=True)
                self.bridge.complete_command(cmd_id, status="EXECUTED", result_message="Bot started")
            elif ctype == "PAUSE":
                self.bot_state = "PAUSED"
                self.bridge.update_bot_config_state(self.account_id, is_running=False)
                self.bridge.complete_command(cmd_id, status="EXECUTED", result_message="Bot paused safely")
            elif ctype == "SYNC_NOW":
                _, _, bot_positions = self._build_portfolio()
                self.sync_open_positions_to_db(bot_positions)
                closed_cnt = self.reconcile_closed_trades(lookback_days=7)
                chart_cnt = self.sync_market_analysis_snapshots(force=True)
                self.push_heartbeat(force=True)
                self.bridge.complete_command(
                    cmd_id,
                    status="EXECUTED",
                    result_message=f"Synced now (closed={closed_cnt}, charts={chart_cnt})",
                )
            elif ctype == "RELOAD_CONFIG":
                ok, msg = self.load_cloud_config()
                if ok:
                    self.sync_market_analysis_snapshots(force=True)
                self.bridge.complete_command(
                    cmd_id, status="EXECUTED" if ok else "FAILED", result_message=msg
                )
            elif ctype == "RESET_CB":
                self.circuit_breaker_tripped = False
                self.bot_state = "PAUSED"
                self.bridge.update_bot_config_state(
                    self.account_id,
                    is_running=False,
                    circuit_breaker_tripped=False,
                    circuit_breaker_reason=None,
                )
                self.bridge.complete_command(
                    cmd_id, status="EXECUTED", result_message="Circuit breaker reset; bot in PAUSED state"
                )
            elif ctype in ("PANIC_CLOSE_BOT", "PANIC_CLOSE_ALL"):
                only_bot = ctype == "PANIC_CLOSE_BOT"
                res = self.executor.close_positions_batch(only_bot_magic=only_bot)
                # Always force PAUSED even on PARTIAL_FAILED
                self.bot_state = "PAUSED"
                self.bridge.update_bot_config_state(self.account_id, is_running=False)
                self.reconcile_closed_trades(lookback_days=2)
                self.bridge.complete_command(
                    cmd_id,
                    status=res.status,
                    result_message=f"Closed={len(res.closed_positions)} Failed={len(res.failed_positions)}",
                    result_payload={
                        "closed": res.closed_positions,
                        "failed": res.failed_positions,
                    },
                )
                self._emit_alert(
                    severity=AlertSeverity.CRITICAL,
                    category="PANIC_CLOSE",
                    message=(
                        f"{ctype} -> {res.status} | Closed={len(res.closed_positions)} "
                        f"Failed={len(res.failed_positions)} | Bot forced PAUSED."
                    ),
                )
            elif ctype == "CLOSE_TICKET":
                target_id = int(payload.get("mt5_position_id", 0))
                mt5 = self.connector._get_mt5()
                positions = list(mt5.positions_get() or [])
                match = next((p for p in positions if int(p.ticket) == target_id), None)
                if not match:
                    self.bridge.complete_command(
                        cmd_id, status="FAILED", result_message=f"Position #{target_id} not open"
                    )
                else:
                    res = self.executor.close_position(match)
                    if res.ok:
                        self.reconcile_closed_trades(lookback_days=2)
                    self.bridge.complete_command(
                        cmd_id,
                        status="EXECUTED" if res.ok else "FAILED",
                        result_message=res.message,
                    )
            else:
                self.bridge.complete_command(
                    cmd_id, status="FAILED", result_message=f"Unknown command {ctype}"
                )
        if cmds:
            self.push_heartbeat(force=True)
        return len(cmds)

    def check_circuit_breaker_and_swap_guard(self, utc_now: datetime) -> None:
        portfolio, _, bot_positions = self._build_portfolio()
        dd = self.risk_manager.evaluate_drawdown(portfolio)

        if dd.cb_level in (
            CircuitBreakerLevel.DAILY_HARD_CLOSE,
            CircuitBreakerLevel.OVERALL_HARD_CLOSE,
        ):
            if dd.should_close_positions and bot_positions:
                self.executor.close_positions_batch(only_bot_magic=True)
            self.circuit_breaker_tripped = True
            self.bot_state = "CIRCUIT_BREAKER_TRIPPED"
            reason = f"{dd.cb_level.value} (Daily={dd.daily_dd_pct}%, Overall={dd.overall_dd_pct}%)"
            self.bridge.update_bot_config_state(
                self.account_id,
                is_running=False,
                circuit_breaker_tripped=True,
                circuit_breaker_reason=reason,
            )
            self._emit_alert(
                severity=AlertSeverity.CRITICAL,
                category="CIRCUIT_BREAKER",
                message=reason,
                dedup_key=f"cb_{dd.cb_level.value}",
                cooldown_seconds=600.0,
            )
            self._record_radar("PORTFOLIO", "CB_TRIP", reason)
            self.push_heartbeat(force=True)
            return

        # Swap-Free Auto-Close Before Rollover (e.g. BTCUSDm before 23:45 UTC)
        for pos in bot_positions:
            for rule in self.symbol_rules.values():
                if (
                    str(pos.symbol) == rule.broker_symbol
                    and rule.auto_close_before_swap
                    and is_past_swap_cutoff(utc_now, rule.swap_close_utc_hhmm)
                ):
                    res = self.executor.close_position(pos, comment="TradeFX_SWAP_GUARD")
                    self._record_radar(
                        rule.canonical_symbol,
                        "SWAP_CLOSE" if res.ok else "SWAP_CLOSE_ERR",
                        f"Auto-close before {rule.swap_close_utc_hhmm} UTC ({res.message})",
                    )

        # Live Auto-Breakeven Guard (moves SL to open_price once profit >= auto_be_rr * initial_risk)
        if self.auto_be_rr is not None and bot_positions:
            mt5 = self.connector._get_mt5()
            for pos in bot_positions:
                open_px = float(pos.price_open)
                cur_sl = float(pos.sl)
                if cur_sl <= 0:
                    continue
                is_buy = int(pos.type) == 0
                # Skip if already at or better than breakeven
                if (is_buy and cur_sl >= open_px) or (not is_buy and cur_sl <= open_px):
                    continue
                init_risk = abs(open_px - cur_sl)
                if init_risk <= 0:
                    continue
                tick = mt5.symbol_info_tick(str(pos.symbol))
                if tick is None:
                    continue
                cur_px = float(tick.bid) if is_buy else float(tick.ask)
                favorable = (cur_px - open_px) if is_buy else (open_px - cur_px)
                if favorable >= init_risk * self.auto_be_rr:
                    mod = self.executor.modify_position_sltp(pos, new_sl=open_px)
                    if mod.ok:
                        self._record_radar(
                            str(pos.symbol),
                            "AUTO_BE",
                            f"Moved SL to BE ({open_px}) on #{int(pos.ticket)}",
                        )

    def sync_market_analysis_snapshots(self, *, force: bool = False) -> int:
        """Tiered 8-TF chart sync: fast TFs (M1/M3/M5 + active LTF/HTF) every 5s, all 8 TFs every 25s."""
        now_mono = time.monotonic()
        need_full = force or (now_mono - self._last_full_chart_sync_ts) >= 25.0
        if not need_full and (now_mono - self._last_chart_sync_ts) < 5.0:
            return 0
        if not self.account_id or not self.owner_id:
            return 0

        utc_now = datetime.now(UTC)
        ltf_tf = str(getattr(self.strategy.params, "ltf_timeframe", "M15")).upper()
        htf_tf = str(getattr(self.strategy.params, "htf_timeframe", "H1")).upper()
        target_tfs: list[str] = (
            list(ALL_TIMEFRAMES)
            if need_full
            else list(dict.fromkeys(["M1", "M3", "M5", ltf_tf, htf_tf]))
        )
        portfolio, _, _ = self._build_portfolio()
        dd = self.risk_manager.evaluate_drawdown(portfolio)
        snapshots: list[dict[str, Any]] = []

        for canonical, rule in self.symbol_rules.items():
            try:
                spec = self.connector.inspect_symbol(canonical, rule.broker_symbol)
                tf_frames: dict[str, Any] = {}
                required_fetch = list(dict.fromkeys([ltf_tf, htf_tf, *target_tfs]))
                for tf_code in required_fetch:
                    bars_n = 181 if tf_code == htf_tf else 161
                    tf_frames[tf_code] = self.connector.fetch_ohlcv_utc(
                        rule.broker_symbol,
                        tf_code,
                        bars=bars_n,
                        server_offset_seconds=self.server_offset_seconds,
                        include_forming_bar=True,
                    )

                ltf_live_df = tf_frames[ltf_tf]
                htf_live_df = tf_frames[htf_tf]
                # Keep strategy zones & signal evaluation 100% anti-repaint (exclude forming bar)
                ltf_closed_df = ltf_live_df.iloc[:-1].reset_index(drop=True)
                htf_closed_df = htf_live_df.iloc[:-1].reset_index(drop=True)
                sess = self.risk_manager.session_filter.evaluate(utc_now, rule)
                news_dec = self.news_filter.evaluate(utc_now, canonical)
                is_weekend_closed = (not rule.allow_weekend) and (utc_now.weekday() >= 5)

                for tf_code in target_tfs:
                    disp_df = tf_frames[tf_code]
                    snap = build_market_analysis_snapshot(
                        account_id=self.account_id,
                        owner_id=self.owner_id,
                        strategy=self.strategy,
                        canonical_symbol=canonical,
                        broker_symbol=rule.broker_symbol,
                        timeframe=tf_code,
                        display_df=disp_df,
                        htf_df=htf_closed_df,
                        ltf_df=ltf_closed_df,
                        current_bid=spec.bid,
                        current_ask=spec.ask,
                        digits=spec.digits,
                        point=spec.point,
                        spread_points=spec.spread_points,
                        max_spread_points=rule.max_spread_points,
                        session_ok=sess.allowed,
                        session_reason=sess.reason,
                        news_blocked=news_dec.blocked,
                        news_reason=news_dec.reason,
                        market_closed_weekend=is_weekend_closed,
                        used_zone_counts=self.used_zone_counts,
                        account_balance=portfolio.balance,
                        account_currency=self.account_currency,
                        risk_per_trade_pct=self.risk_config.risk_per_trade_pct,
                        daily_dd_used_pct=dd.daily_dd_pct,
                        volume_min=spec.volume_min,
                        volume_step=spec.volume_step,
                        volume_max=spec.volume_max,
                        profit_calc=self.connector.calc_profit,
                        data_dir=self.settings.data_dir,
                    )
                    snapshots.append(snap)
            except (RuntimeError, ValueError, KeyError, httpx.HTTPError) as exc:
                logger.warning("Chart snapshot skipped for %s: %s", canonical, exc)

        if snapshots:
            try:
                self.bridge.upsert_market_analysis_snapshots(snapshots)
                self._last_chart_sync_ts = now_mono
                if need_full:
                    self._last_full_chart_sync_ts = now_mono
            except httpx.HTTPError as exc:
                logger.warning("Transient Supabase error during chart sync (will retry): %s", exc)
                return 0
        return len(snapshots)

    def evaluate_signals_once(self) -> None:
        if self.bot_state != "RUNNING":
            return
        utc_now = datetime.now(UTC)
        portfolio, _, bot_positions = self._build_portfolio()
        for canonical, rule in self.symbol_rules.items():
            if not rule.is_enabled:
                continue
            try:
                spec = self.connector.inspect_symbol(canonical, rule.broker_symbol)
                ltf_df = self.connector.fetch_ohlcv_utc(
                    rule.broker_symbol,
                    self.strategy.params.ltf_timeframe,
                    bars=120,
                    server_offset_seconds=self.server_offset_seconds,
                )
                bar_key = f"{canonical}:{self.strategy.params.ltf_timeframe}"
                latest_bar_iso = str(ltf_df["time"].iloc[-1])
                if self.last_processed_bars.get(bar_key) == latest_bar_iso:
                    continue

                htf_df = self.connector.fetch_ohlcv_utc(
                    rule.broker_symbol,
                    self.strategy.params.htf_timeframe,
                    bars=160,
                    server_offset_seconds=self.server_offset_seconds,
                )
                sig = self.strategy.evaluate(
                    canonical_symbol=canonical,
                    htf_df=htf_df,
                    ltf_df=ltf_df,
                    current_bid=spec.bid,
                    current_ask=spec.ask,
                    used_zone_counts=self.used_zone_counts,
                )
                self.last_processed_bars[bar_key] = latest_bar_iso
                self._persist_runtime_state()

                if sig.action == SignalAction.HOLD:
                    self._record_radar(canonical, "HOLD", sig.reason)
                    continue

                sym_open = sum(1 for p in bot_positions if str(p.symbol) == rule.broker_symbol)
                sym_portfolio = PortfolioState(
                    **{**portfolio.__dict__, "open_positions_for_symbol": sym_open}
                )
                decision = self.risk_manager.evaluate_entry(
                    utc_now=utc_now,
                    side=sig.action.value,
                    entry_price=sig.entry_price,
                    stop_loss=sig.stop_loss,
                    take_profit=sig.take_profit,
                    symbol_spec=spec,
                    symbol_rule=rule,
                    portfolio=sym_portfolio,
                    profit_calc=self.connector.calc_profit,
                    margin_calc=self.connector.calc_margin,
                )
                if not decision.approved:
                    self._record_radar(canonical, "SKIP", decision.reason)
                    continue

                # Compute deterministic 6-factor Entry Risk Score & enforce optional min_entry_score
                dd_now = self.risk_manager.evaluate_drawdown(sym_portfolio)
                ltf_atr_val = float(compute_atr(ltf_df, 14).iloc[-1])
                risk_dist = abs(sig.entry_price - sig.stop_loss)
                rr_actual = abs(sig.take_profit - sig.entry_price) / max(risk_dist, 1e-9)
                sl_atr_actual = risk_dist / max(ltf_atr_val, 1e-9)
                htf_bias_val = str(sig.metadata.get("htf_bias", "NEUTRAL"))
                assessment = score_entry_setup(
                    side="BUY" if sig.action == SignalAction.BUY else "SELL",
                    htf_bias=htf_bias_val,
                    ema_bias=htf_bias_val,
                    bos_bias=htf_bias_val,
                    has_zone=bool(sig.zone_id),
                    zone_used_count=int(self.used_zone_counts.get(sig.zone_id or "", 0)),
                    rr_ratio=rr_actual,
                    spread_points=spec.spread_points,
                    max_spread_points=rule.max_spread_points,
                    session_ok=True,
                    session_reason="Active",
                    news_blocked=False,
                    news_reason="",
                    market_closed_weekend=False,
                    daily_dd_used_pct=dd_now.daily_dd_pct,
                    sl_atr_mult=sl_atr_actual,
                )
                if assessment.score < self.min_entry_score:
                    self._record_radar(
                        canonical,
                        "SKIP",
                        f"SCORE {assessment.score} < MIN {self.min_entry_score} ({assessment.grade_label})",
                    )
                    continue

                exec_res = self.executor.open_market_order(
                    broker_symbol=rule.broker_symbol,
                    side=sig.action.value,
                    volume=decision.lot_size,
                    stop_loss=sig.stop_loss,
                    take_profit=sig.take_profit,
                    deviation_points=rule.max_deviation_points,
                    comment=f"TFX_{canonical}",
                )
                if exec_res.ok:
                    if exec_res.position_id is not None:
                        self._position_signal_meta[int(exec_res.position_id)] = {
                            "risk_score": assessment.score,
                            "risk_grade": assessment.grade,
                            "risk_grade_label": assessment.grade_label,
                            "signal_reason": sig.reason,
                            "rr_target": round(rr_actual, 2),
                        }
                    if sig.zone_id:
                        self.used_zone_counts[sig.zone_id] = (
                            self.used_zone_counts.get(sig.zone_id, 0) + 1
                        )
                    self._record_radar(
                        canonical,
                        sig.action.value,
                        f"FILLED {decision.lot_size} lot [{assessment.grade_label} {assessment.score}]",
                    )
                    self._emit_alert(
                        severity=AlertSeverity.INFO,
                        category="TRADE_OPENED",
                        message=(
                            f"{canonical} {sig.action.value} {decision.lot_size} lot @ {exec_res.price} | "
                            f"SL={sig.stop_loss} TP={sig.take_profit} | {sig.reason}"
                        ),
                        persist_db=False,
                    )
                    _, _, fresh_pos = self._build_portfolio()
                    self.sync_open_positions_to_db(fresh_pos)
                else:
                    self._record_radar(canonical, "ORDER_ERR", exec_res.message)
            except Exception as exc:
                logger.exception("Evaluation error for %s", canonical)
                self._record_radar(canonical, "ERROR", str(exc)[:80])

    def run_forever(self, *, once: bool = False, poll_seconds: float = 5.0) -> None:
        self.notifier.start()
        try:
            if not self.preflight_reconcile():
                raise RuntimeError(
                    "Preflight reconciliation failed; check logs and Supabase account setup."
                )
            logger.info(
                "TradeFX Live Worker ONLINE | account=%s | state=%s | instance=%s",
                self.account_id,
                self.bot_state,
                self.instance_id,
            )
            self._emit_alert(
                severity=AlertSeverity.INFO,
                category="WORKER_ONLINE",
                message=(
                    f"TradeFX Worker ONLINE | state={self.bot_state} | "
                    f"strategy={self.strategy.code} | auto_be={self.auto_be_rr}"
                ),
                persist_db=False,
            )
            while True:
                try:
                    self.news_filter.refresh_if_stale()
                    self.process_commands()
                    self.check_circuit_breaker_and_swap_guard(datetime.now(UTC))
                    if self.reconcile_closed_trades(lookback_days=2) > 0:
                        self.push_heartbeat(force=True)
                    self.evaluate_signals_once()
                    self.sync_market_analysis_snapshots(force=False)
                    self.push_heartbeat()
                except httpx.HTTPError as exc:
                    logger.warning("Transient Supabase network error in main loop (retrying): %s", exc)
                except RuntimeError as exc:
                    logger.warning("MT5 IPC error detected (%s); attempting auto-reconnect...", exc)
                    self.bot_state = "ERROR_RECONNECT"
                    try:
                        self.connector.shutdown()
                    except RuntimeError:
                        pass
                    time.sleep(5.0)
                    try:
                        self.connector.connect()
                        if self.preflight_reconcile():
                            logger.info("MT5 IPC reconnected and reconciled cleanly.")
                    except RuntimeError as rec_exc:
                        logger.warning("MT5 still unreachable (%s); will retry on next cycle.", rec_exc)
                if once:
                    break
                time.sleep(poll_seconds)
        finally:
            self.notifier.stop()
