"""Command-line interface for TradeFX Phase 1 (preflight, fetch-data, backtest)."""

from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
from dotenv import load_dotenv

from tradefx_bot.backtest.event_backtester import EventBacktester
from tradefx_bot.core.config import (
    BotSettings,
    RiskConfig,
    SMCStrategyParams,
    SnDStrategyParams,
    SnRStrategyParams,
)
from tradefx_bot.core.lock import AccountProcessLock
from tradefx_bot.mt5.connector import MT5Connector
from tradefx_bot.mt5.order_executor import MT5OrderExecutor
from tradefx_bot.notify.telegram_queue import AlertSeverity, TelegramAlertQueue
from tradefx_bot.sessions.news_filter import HighImpactNewsFilter
from tradefx_bot.strategies.factory import SUPPORTED_STRATEGIES, build_strategy
from tradefx_bot.strategies.smc_strategy import SMCStrategy
from tradefx_bot.strategies.snd_strategy import SnDStrategy
from tradefx_bot.strategies.snr_multi_tf import SnRMultiTFStrategy
from tradefx_bot.sync.migrator import apply_supabase_migrations, verify_supabase_schema
from tradefx_bot.sync.supabase_bridge import SupabaseBridge
from tradefx_bot.sync.worker import LiveBotWorker


def cmd_preflight(settings: BotSettings) -> int:
    with AccountProcessLock(settings.data_dir, f"preflight_{settings.mt5_login}"):
        conn = MT5Connector(settings)
        conn.connect()
        try:
            report = conn.run_preflight()
            acc = report.account
            print("=== TradeFX MT5 Preflight Report ===")
            if acc:
                print(
                    f"Account : {acc.login} @ {acc.server} | Currency: {acc.currency} "
                    f"| Balance: {acc.balance:,.2f} | Equity: {acc.equity:,.2f} | Leverage: 1:{acc.leverage}"
                )
                print(
                    f"Modes   : margin_mode={acc.margin_mode} (2=HEDGING) "
                    f"| algo_trading_allowed={acc.algo_trading_allowed}"
                )
            print(f"UTC Off : server_offset_seconds={report.server_offset_seconds}s")
            for sym, spec in report.symbols.items():
                print(
                    f"Symbol  : {sym} ({spec.broker_symbol}) | Bid={spec.bid} Ask={spec.ask} "
                    f"| Spread={spec.spread_points}pt | Fill={spec.filling_mode_name} "
                    f"| Lot=[{spec.volume_min}..{spec.volume_max} step {spec.volume_step}] "
                    f"| Stops={spec.trade_stops_level}pt Freeze={spec.trade_freeze_level}pt "
                    f"| Swap(L/S)=({spec.swap_long}/{spec.swap_short})"
                )
            for w in report.warnings:
                print(f"[WARN]  {w}")
            for e in report.errors:
                print(f"[ERROR] {e}")
            print(f"RESULT  : {'PASS' if report.ok else 'FAIL'}")
            return 0 if report.ok else 1
        finally:
            conn.shutdown()


def cmd_fetch_data(settings: BotSettings, bars: int) -> int:
    conn = MT5Connector(settings)
    conn.connect()
    try:
        report = conn.run_preflight()
        offset = report.server_offset_seconds
        rules = settings.default_symbol_rules()
        for canonical, rule in rules.items():
            for tf in ("H1", "M15"):
                df = conn.fetch_ohlcv_utc(
                    rule.broker_symbol, tf, bars=bars, server_offset_seconds=offset
                )
                out_path = conn.save_ohlcv_parquet(df, canonical, tf)
                print(
                    f"Saved {canonical} {tf}: {len(df)} closed True-UTC bars "
                    f"[{df['time'].iloc[0]} -> {df['time'].iloc[-1]}] -> {out_path}"
                )
        return 0
    finally:
        conn.shutdown()


def cmd_backtest(
    settings: BotSettings,
    symbol: str,
    initial_balance: float,
    currency: str = "USD",
    strategy_code: str = "SMC_V1",
    auto_be_rr: float | None = None,
    upload: bool = False,
) -> int:
    canonical = symbol.upper()
    rules = settings.default_symbol_rules()
    if canonical not in rules:
        print(f"Unknown symbol '{canonical}'. Available: {list(rules.keys())}")
        return 1

    htf_path = settings.data_dir / "ohlcv" / f"{canonical}_H1.parquet"
    ltf_path = settings.data_dir / "ohlcv" / f"{canonical}_M15.parquet"
    if not htf_path.exists() or not ltf_path.exists():
        print(f"Missing local parquet data. Run `tradefx fetch-data` first ({htf_path}).")
        return 1

    htf_df = pd.read_parquet(htf_path)
    ltf_df = pd.read_parquet(ltf_path)

    point = 0.001 if canonical == "XAUUSD" else 0.01
    contract_size = 100.0 if canonical == "XAUUSD" else 1.0
    leverage = 100 if canonical == "XAUUSD" else 20

    # Walk-Forward verified defaults when running SMC_V1
    default_override = (
        {
            "require_bos": False,
            "use_htf_ema_filter": True,
            "sl_buffer_atr_mult": 1.2,
            "min_sl_atr_mult": 1.2,
            "min_rr_ratio": 2.5,
        }
        if strategy_code.upper() == "SMC_V1"
        else {}
    )
    strategy = build_strategy(strategy_code, default_override)
    params = strategy.params

    bt = EventBacktester(
        strategy=strategy,
        risk_config=RiskConfig(est_commission_per_lot=settings.est_commission_per_lot),
        symbol_rule=rules[canonical],
        point=point,
        contract_size=contract_size,
        leverage=leverage,
        auto_be_rr=auto_be_rr,
    )
    res = bt.run(
        htf_df=htf_df,
        ltf_df=ltf_df,
        initial_balance=initial_balance,
        currency=currency,
    )
    print(f"=== TradeFX Backtest Report ({res.canonical_symbol} | {res.strategy_code}) ===")
    print(
        f"Range   : {ltf_df['time'].iloc[0]} -> {ltf_df['time'].iloc[-1]} ({len(ltf_df)} M15 bars)"
    )
    print(
        f"Balance : {res.initial_balance:,.2f} -> {res.final_balance:,.2f} {currency} "
        f"({res.net_return_pct:+.2f}%)"
    )
    print(
        f"Trades  : {res.total_trades} (W:{res.wins} / L:{res.losses}) | "
        f"WinRate: {res.win_rate_pct:.2f}% | PF: {res.profit_factor:.2f} | "
        f"MaxDD: {res.max_drawdown_pct:.2f}% | Exp: {res.expectancy:+.2f}"
    )
    if res.barakah_summary:
        b = res.barakah_summary
        print(
            f"Barakah : Allocatable={b.allocatable_profit:,.2f} | "
            f"Owner 50%={b.owner_share_amount:,.2f} | Infaq 50%={b.charity_share_amount:,.2f}"
        )
        for bucket in b.buckets:
            print(
                f"  - [{bucket.priority_order}] {bucket.name} ({bucket.allocation_pct:.0f}%): "
                f"{bucket.amount:,.2f} {b.currency} ({bucket.dalil_reference})"
            )

    if upload:
        if (
            not settings.supabase_url
            or not settings.supabase_service_role_key
            or settings.supabase_service_role_key.startswith("CHANGE_ME")
        ):
            print("[WARN] Cannot upload: SUPABASE_SERVICE_ROLE_KEY not configured in .env")
            return 1
        bridge = SupabaseBridge(settings.supabase_url, settings.supabase_service_role_key)
        try:
            cloud_acc = bridge.find_account(
                account_id=settings.tradefx_account_id,
                mt5_login=settings.mt5_login,
                mt5_server=settings.mt5_server,
            )
            if not cloud_acc:
                print("[WARN] Cannot upload: no trading_accounts row found in Supabase yet.")
                return 1
            bridge.insert_backtest_run(
                {
                    "owner_id": cloud_acc["owner_id"],
                    "strategy_code": res.strategy_code,
                    "canonical_symbol": res.canonical_symbol,
                    "htf_timeframe": params.htf_timeframe,
                    "ltf_timeframe": params.ltf_timeframe,
                    "start_date": str(pd.Timestamp(ltf_df["time"].iloc[0]).date()),
                    "end_date": str(pd.Timestamp(ltf_df["time"].iloc[-1]).date()),
                    "total_trades": res.total_trades,
                    "win_rate_pct": res.win_rate_pct,
                    "profit_factor": res.profit_factor,
                    "max_dd_pct": res.max_drawdown_pct,
                    "net_return_pct": res.net_return_pct,
                    "params_snapshot": params.model_dump(),
                    "notes": f"CLI upload ({len(ltf_df)} M15 bars, init={initial_balance} {currency})",
                }
            )
            print("Uploaded backtest summary to Supabase backtest_runs (visible in Backtest Lab).")
        finally:
            bridge.close()
    return 0


def cmd_tune(settings: BotSettings, symbol: str, initial_balance: float) -> int:
    """Walk-forward (70% In-Sample / 30% Out-of-Sample) SnR parameter audit."""
    canonical = symbol.upper()
    rules = settings.default_symbol_rules()
    if canonical not in rules:
        print(f"Unknown symbol '{canonical}'.")
        return 1
    htf_path = settings.data_dir / "ohlcv" / f"{canonical}_H1.parquet"
    ltf_path = settings.data_dir / "ohlcv" / f"{canonical}_M15.parquet"
    if not htf_path.exists() or not ltf_path.exists():
        print("Missing parquet data. Run `tradefx fetch-data --bars 10000` first.")
        return 1

    htf_df = pd.read_parquet(htf_path)
    ltf_df = pd.read_parquet(ltf_path)
    split_idx = int(len(ltf_df) * 0.70)
    ltf_is = ltf_df.iloc[:split_idx].reset_index(drop=True)
    ltf_oos = ltf_df.iloc[max(0, split_idx - 80) :].reset_index(drop=True)

    point = 0.001 if canonical == "XAUUSD" else 0.01
    contract_size = 100.0 if canonical == "XAUUSD" else 1.0
    leverage = 100 if canonical == "XAUUSD" else 20

    candidates = [
        ("Default(N3,T2,EMA50,RR2.0)", SnRStrategyParams(fractal_period=3, min_zone_touches=2, use_htf_ema_filter=True, min_rr_ratio=2.0)),
        ("Relaxed(N2,T2,EMA50,RR2.0)", SnRStrategyParams(fractal_period=2, min_zone_touches=2, use_htf_ema_filter=True, min_rr_ratio=2.0)),
        ("NoEMA(N3,T2,NoEMA,RR2.0)", SnRStrategyParams(fractal_period=3, min_zone_touches=2, use_htf_ema_filter=False, min_rr_ratio=2.0)),
        ("Swing(N2,T2,NoEMA,RR2.5)", SnRStrategyParams(fractal_period=2, min_zone_touches=2, use_htf_ema_filter=False, min_rr_ratio=2.5)),
        ("WiderZone(N3,T2,Pad0.4,RR2.0)", SnRStrategyParams(fractal_period=3, min_zone_touches=2, zone_padding_atr_mult=0.40, use_htf_ema_filter=True, min_rr_ratio=2.0)),
        ("SingleTouch(N3,T1,EMA50,RR2.0)", SnRStrategyParams(fractal_period=3, min_zone_touches=1, zone_padding_atr_mult=0.35, use_htf_ema_filter=True, min_rr_ratio=2.0)),
    ]

    print(f"=== Walk-Forward SnR Audit ({canonical} | IS={len(ltf_is)} bars / OOS={len(ltf_oos)} bars) ===")
    print(f"{'Preset':<30} | {'IS Trd':>6} {'IS WR%':>7} {'IS PF':>6} {'IS Ret%':>8} | {'OOS Trd':>7} {'OOS PF':>6} {'OOS Ret%':>8} {'OOS DD%':>7}")
    print("-" * 105)
    for label, p in candidates:
        bt_is = EventBacktester(
            strategy=SnRMultiTFStrategy(p),
            risk_config=RiskConfig(est_commission_per_lot=settings.est_commission_per_lot),
            symbol_rule=rules[canonical],
            point=point,
            contract_size=contract_size,
            leverage=leverage,
        ).run(htf_df=htf_df, ltf_df=ltf_is, initial_balance=initial_balance)
        bt_oos = EventBacktester(
            strategy=SnRMultiTFStrategy(p),
            risk_config=RiskConfig(est_commission_per_lot=settings.est_commission_per_lot),
            symbol_rule=rules[canonical],
            point=point,
            contract_size=contract_size,
            leverage=leverage,
        ).run(htf_df=htf_df, ltf_df=ltf_oos, initial_balance=initial_balance)
        print(
            f"{label:<30} | {bt_is.total_trades:>6} {bt_is.win_rate_pct:>6.1f}% {bt_is.profit_factor:>6.2f} {bt_is.net_return_pct:>+7.2f}% "
            f"| {bt_oos.total_trades:>7} {bt_oos.profit_factor:>6.2f} {bt_oos.net_return_pct:>+7.2f}% {bt_oos.max_drawdown_pct:>6.2f}%"
        )
    return 0


def cmd_compare(settings: BotSettings, symbol: str, initial_balance: float) -> int:
    """Honest 70/30 Walk-Forward comparison across SnR, SnD, and SMC (with & without Auto-BE 1:1)."""
    canonical = symbol.upper()
    rules = settings.default_symbol_rules()
    if canonical not in rules:
        print(f"Unknown symbol '{canonical}'.")
        return 1
    htf_path = settings.data_dir / "ohlcv" / f"{canonical}_H1.parquet"
    ltf_path = settings.data_dir / "ohlcv" / f"{canonical}_M15.parquet"
    if not htf_path.exists() or not ltf_path.exists():
        print("Missing parquet data. Run `tradefx fetch-data --bars 10000` first.")
        return 1

    htf_df = pd.read_parquet(htf_path)
    ltf_df = pd.read_parquet(ltf_path)
    split_idx = int(len(ltf_df) * 0.70)
    ltf_is = ltf_df.iloc[:split_idx].reset_index(drop=True)
    ltf_oos = ltf_df.iloc[max(0, split_idx - 80) :].reset_index(drop=True)

    point = 0.001 if canonical == "XAUUSD" else 0.01
    contract_size = 100.0 if canonical == "XAUUSD" else 1.0
    leverage = 100 if canonical == "XAUUSD" else 20

    # (label, strategy_factory, auto_be_rr)
    configs = [
        ("SnR_Wider(SL1.0,NoBE)", lambda: SnRMultiTFStrategy(SnRStrategyParams(fractal_period=3, min_zone_touches=2, zone_padding_atr_mult=0.40, sl_buffer_atr_mult=1.00, use_htf_ema_filter=True, min_rr_ratio=2.0)), None),
        ("SnD_EMA(SL1.0,NoBE)", lambda: SnDStrategy(SnDStrategyParams(sl_buffer_atr_mult=1.0, min_sl_atr_mult=1.0, use_htf_ema_filter=True, require_pattern=True, min_rr_ratio=2.0)), None),
        ("SnD_EMA(SL1.0,BE1.0)", lambda: SnDStrategy(SnDStrategyParams(sl_buffer_atr_mult=1.0, min_sl_atr_mult=1.0, use_htf_ema_filter=True, require_pattern=True, min_rr_ratio=2.0)), 1.0),
        ("SnD_Mom(SL1.2,NoBE)", lambda: SnDStrategy(SnDStrategyParams(impulse_body_atr_mult=1.0, sl_buffer_atr_mult=1.2, min_sl_atr_mult=1.2, use_htf_ema_filter=True, require_pattern=False, min_rr_ratio=2.0)), None),
        ("SnD_Mom(SL1.2,BE1.0)", lambda: SnDStrategy(SnDStrategyParams(impulse_body_atr_mult=1.0, sl_buffer_atr_mult=1.2, min_sl_atr_mult=1.2, use_htf_ema_filter=True, require_pattern=False, min_rr_ratio=2.0)), 1.0),
        ("SMC_BOS_FVG(NoBE)", lambda: SMCStrategy(SMCStrategyParams(require_bos=True, require_sweep=False, sl_buffer_atr_mult=1.0, min_sl_atr_mult=1.0, min_rr_ratio=2.0)), None),
        ("SMC_BOS_FVG(BE1.0)", lambda: SMCStrategy(SMCStrategyParams(require_bos=True, require_sweep=False, sl_buffer_atr_mult=1.0, min_sl_atr_mult=1.0, min_rr_ratio=2.0)), 1.0),
        ("SMC_BOS+EMA(SL1.2,NoBE)", lambda: SMCStrategy(SMCStrategyParams(require_bos=True, use_htf_ema_filter=True, sl_buffer_atr_mult=1.2, min_sl_atr_mult=1.2, min_rr_ratio=2.0)), None),
        ("SMC_BOS+EMA(SL1.2,BE1.0)", lambda: SMCStrategy(SMCStrategyParams(require_bos=True, use_htf_ema_filter=True, sl_buffer_atr_mult=1.2, min_sl_atr_mult=1.2, min_rr_ratio=2.0)), 1.0),
        ("SMC_Sweep(SL1.2,NoBE)", lambda: SMCStrategy(SMCStrategyParams(require_bos=True, require_sweep=True, sl_buffer_atr_mult=1.2, min_sl_atr_mult=1.2, min_rr_ratio=2.0)), None),
        ("SMC_FVG_EMA(NoBOS,RR2.5)", lambda: SMCStrategy(SMCStrategyParams(require_bos=False, use_htf_ema_filter=True, sl_buffer_atr_mult=1.2, min_sl_atr_mult=1.2, min_rr_ratio=2.5)), None),
        ("SMC_FVG_EMA(NoBOS,BE1.0)", lambda: SMCStrategy(SMCStrategyParams(require_bos=False, use_htf_ema_filter=True, sl_buffer_atr_mult=1.2, min_sl_atr_mult=1.2, min_rr_ratio=2.5)), 1.0),
    ]

    print(f"=== Strategy Arena 70/30 Walk-Forward ({canonical} | IS={len(ltf_is)} / OOS={len(ltf_oos)} M15 bars) ===", flush=True)
    print(f"{'Strategy':<26} | {'IS Trd':>6} {'IS WR%':>7} {'IS PF':>6} {'IS Ret%':>8} | {'OOS Trd':>7} {'OOS WR%':>7} {'OOS PF':>6} {'OOS Ret%':>8} {'OOS DD%':>7}", flush=True)
    print("-" * 116, flush=True)
    for label, factory, auto_be in configs:
        rc = RiskConfig(est_commission_per_lot=settings.est_commission_per_lot)
        bt_is = EventBacktester(
            strategy=factory(),
            risk_config=rc,
            symbol_rule=rules[canonical],
            point=point,
            contract_size=contract_size,
            leverage=leverage,
            auto_be_rr=auto_be,
        ).run(htf_df=htf_df, ltf_df=ltf_is, initial_balance=initial_balance)
        bt_oos = EventBacktester(
            strategy=factory(),
            risk_config=rc,
            symbol_rule=rules[canonical],
            point=point,
            contract_size=contract_size,
            leverage=leverage,
            auto_be_rr=auto_be,
        ).run(htf_df=htf_df, ltf_df=ltf_oos, initial_balance=initial_balance)
        print(
            f"{label:<26} | {bt_is.total_trades:>6} {bt_is.win_rate_pct:>6.1f}% {bt_is.profit_factor:>6.2f} {bt_is.net_return_pct:>+7.2f}% "
            f"| {bt_oos.total_trades:>7} {bt_oos.win_rate_pct:>6.1f}% {bt_oos.profit_factor:>6.2f} {bt_oos.net_return_pct:>+7.2f}% {bt_oos.max_drawdown_pct:>6.2f}%",
            flush=True,
        )
    return 0


def cmd_db_migrate() -> int:
    repo_root = Path(__file__).resolve().parents[4]
    load_dotenv(repo_root / ".env")
    db_url = os.getenv("DATABASE_URL", "")
    if not db_url:
        print("ERROR: DATABASE_URL not found in root .env")
        return 1
    applied = apply_supabase_migrations(db_url, repo_root / "supabase")
    print(f"Applied SQL files: {', '.join(applied)}")
    summary = verify_supabase_schema(db_url)
    tables = summary["tables"]
    rls_ok = all(rls for _, rls in tables)
    print(f"Verified {len(tables)} public tables (All RLS enabled={rls_ok}):")
    for tbl, rls in tables:
        print(f"  - {tbl:<26} RLS={rls}")
    print(f"Seeded strategies: {summary['strategies']}")
    return 0 if rls_ok else 1


def cmd_demo_smoke_order(settings: BotSettings, symbol: str, *, keep_open: bool = False) -> int:
    if settings.mt5_account_type != "DEMO":
        print("BLOCKED: demo-smoke-order is strictly restricted to MT5_ACCOUNT_TYPE=DEMO")
        return 1
    rules = settings.default_symbol_rules()
    canonical = symbol.upper()
    if canonical not in rules:
        print(f"Unknown symbol: {canonical}")
        return 1

    conn = MT5Connector(settings)
    conn.connect()
    try:
        report = conn.run_preflight()
        if not report.ok or canonical not in report.symbols:
            print(f"Preflight failed: {report.errors}")
            return 1
        # Fetch fresh tick right before order submission to prevent stale-quote 10016
        spec = conn.inspect_symbol(canonical, rules[canonical].broker_symbol)
        executor = MT5OrderExecutor(conn, magic_number=settings.mt5_magic_number)
        # Anchor BUY SL strictly below BID and TP strictly above ASK with ~0.3% cushion
        pct_pts = int((spec.bid * 0.003) / spec.point) if spec.point > 0 else 2000
        cushion_pts = max(spec.spread_points * 5, spec.trade_stops_level * 2, pct_pts, 2000)
        sl = round(spec.bid - cushion_pts * spec.point, spec.digits)
        tp = round(spec.ask + cushion_pts * 2 * spec.point, spec.digits)
        open_res = executor.open_market_order(
            broker_symbol=spec.broker_symbol,
            side="BUY",
            volume=spec.volume_min,
            stop_loss=sl,
            take_profit=tp,
            deviation_points=rules[canonical].max_deviation_points,
            comment="TradeFX_SMOKE",
        )
        print(f"OPEN  : {open_res}")
        if not open_res.ok:
            return 1
        if keep_open:
            print("KEEP_OPEN: Position left open on DEMO account for visual Cockpit / Close test.")
            return 0
        time.sleep(1.0)
        close_res = executor.close_positions_batch(only_bot_magic=True)
        print(f"CLOSE : {close_res}")
        return 0 if close_res.status == "EXECUTED" else 1
    finally:
        conn.shutdown()


def cmd_news(settings: BotSettings) -> int:
    nf = HighImpactNewsFilter(
        enabled=True,
        before_minutes=settings.news_before_minutes,
        after_minutes=settings.news_after_minutes,
        cache_path=settings.data_dir / "news_cache.json",
    )
    nf.refresh_if_stale(force=True)
    events = nf.high_impact_events()
    wib = ZoneInfo("Asia/Jakarta")
    now_utc = datetime.now(UTC)
    print(
        f"=== High-Impact USD News Calendar (Buffer -{settings.news_before_minutes}m / +{settings.news_after_minutes}m on XAUUSD) ==="
    )
    if not events:
        print("No high-impact USD events returned for this week (or feed temporarily unavailable).")
        return 0
    for ev in events:
        dt_wib = ev.event_time_utc.astimezone(wib).strftime("%Y-%m-%d %H:%M WIB")
        dt_utc = ev.event_time_utc.strftime("%Y-%m-%d %H:%M UTC")
        marker = " [UPCOMING]" if ev.event_time_utc >= now_utc else " [PAST]"
        print(f"  - {dt_wib} ({dt_utc}) | {ev.country} {ev.impact} | {ev.title}{marker}")
    dec = nf.evaluate(now_utc, "XAUUSD")
    print(f"Current XAUUSD News Guard: {'BLOCKED (' + dec.reason + ')' if dec.blocked else 'CLEAR'}")
    return 0


def cmd_test_telegram(settings: BotSettings) -> int:
    q = TelegramAlertQueue(
        enabled=settings.telegram_enabled,
        bot_token=settings.telegram_bot_token,
        chat_id=settings.telegram_chat_id,
    )
    try:
        ok, msg = q.send_now(
            AlertSeverity.INFO,
            "SELF_TEST",
            f"TradeFX Telegram alert bridge connected (env={settings.app_env}, login={settings.mt5_login}).",
        )
        print(f"Telegram test: {'PASS' if ok else 'FAIL'} ({msg})")
        return 0 if ok else 1
    finally:
        q.stop()


def cmd_run_worker(settings: BotSettings, *, once: bool) -> int:
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    if (
        not settings.supabase_url
        or not settings.supabase_service_role_key
        or settings.supabase_service_role_key.startswith("CHANGE_ME")
    ):
        print(
            "ERROR: Fill SUPABASE_SERVICE_ROLE_KEY in apps/bot-engine/.env "
            "(Supabase Dashboard -> Project Settings -> API -> service_role Reveal) before running `tradefx run`."
        )
        return 1

    with AccountProcessLock(settings.data_dir, f"worker_{settings.mt5_login}"):
        conn = MT5Connector(settings)
        conn.connect()
        bridge = SupabaseBridge(settings.supabase_url, settings.supabase_service_role_key)
        try:
            worker = LiveBotWorker(settings=settings, connector=conn, bridge=bridge)
            worker.run_forever(once=once)
            return 0
        except KeyboardInterrupt:
            print("Shutting down TradeFX worker gracefully...")
            return 0
        finally:
            bridge.close()
            conn.shutdown()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="tradefx", description="TradeFX Bot Engine CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("preflight", help="Run MT5 Preflight checks (Hedging, Algo, Filling, Symbols)")
    sub.add_parser("db-migrate", help="Apply Supabase SQL migrations & seed, then verify RLS")
    sub.add_parser("news", help="Inspect this week's High-Impact USD news calendar (CPI/NFP/FOMC)")
    sub.add_parser("test-telegram", help="Send a 1-way test alert via Telegram Bot API")

    p_run = sub.add_parser("run", help="Run Live Bot Daemon connected to MT5 & Supabase Command Bus")
    p_run.add_argument("--once", action="store_true", help="Execute 1 full heartbeat/command cycle and exit")

    p_fetch = sub.add_parser("fetch-data", help="Download True-UTC OHLCV to local .parquet files")
    p_fetch.add_argument("--bars", type=int, default=2000)

    p_bt = sub.add_parser("backtest", help="Run local event-driven backtest + Barakah 50/50 recap")
    p_bt.add_argument("--symbol", default="XAUUSD", help="Canonical symbol (XAUUSD or BTCUSD)")
    p_bt.add_argument(
        "--strategy",
        default="SMC_V1",
        choices=SUPPORTED_STRATEGIES,
        help="Strategy code (SNR_MULTI_TF_V1, SND_V1, SMC_V1)",
    )
    p_bt.add_argument("--auto-be", type=float, default=None, help="Optional Auto-Breakeven trigger in R (e.g. 1.0)")
    p_bt.add_argument("--balance", type=float, default=10_000.0)
    p_bt.add_argument("--currency", default="USD", help="Backtest simulation currency (default USD)")
    p_bt.add_argument("--upload", action="store_true", help="Upload summary metrics to Supabase Backtest Lab")

    p_tune = sub.add_parser("tune", help="Run 70/30 walk-forward In-Sample vs Out-of-Sample SnR audit")
    p_tune.add_argument("--symbol", default="XAUUSD", help="Canonical symbol (XAUUSD or BTCUSD)")
    p_tune.add_argument("--balance", type=float, default=10_000.0)

    p_cmp = sub.add_parser("compare", help="Compare SnR, SnD, and SMC (with/without Auto-BE) on 70/30 WF")
    p_cmp.add_argument("--symbol", default="XAUUSD", help="Canonical symbol (XAUUSD or BTCUSD)")
    p_cmp.add_argument("--balance", type=float, default=10_000.0)

    p_smoke = sub.add_parser("demo-smoke-order", help="Open (& optionally close) 0.01 lot DEMO test")
    p_smoke.add_argument("--symbol", default="BTCUSD", help="Symbol to smoke-test (default BTCUSD)")
    p_smoke.add_argument(
        "--keep-open",
        action="store_true",
        help="Leave the 0.01 lot DEMO test position open so you can inspect & close it from Web Cockpit",
    )

    args = parser.parse_args(argv)
    settings = BotSettings()

    if args.command == "preflight":
        return cmd_preflight(settings)
    if args.command == "db-migrate":
        return cmd_db_migrate()
    if args.command == "news":
        return cmd_news(settings)
    if args.command == "test-telegram":
        return cmd_test_telegram(settings)
    if args.command == "run":
        return cmd_run_worker(settings, once=args.once)
    if args.command == "fetch-data":
        return cmd_fetch_data(settings, bars=args.bars)
    if args.command == "backtest":
        return cmd_backtest(
            settings,
            symbol=args.symbol,
            initial_balance=args.balance,
            currency=args.currency,
            strategy_code=args.strategy,
            auto_be_rr=args.auto_be,
            upload=args.upload,
        )
    if args.command == "tune":
        return cmd_tune(settings, symbol=args.symbol, initial_balance=args.balance)
    if args.command == "compare":
        return cmd_compare(settings, symbol=args.symbol, initial_balance=args.balance)
    if args.command == "demo-smoke-order":
        return cmd_demo_smoke_order(settings, symbol=args.symbol, keep_open=args.keep_open)
    return 1


if __name__ == "__main__":
    sys.exit(main())
