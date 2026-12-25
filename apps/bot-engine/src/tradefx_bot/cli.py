"""Command-line interface for TradeFX Phase 1 (preflight, fetch-data, backtest)."""

from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv

from tradefx_bot.backtest.event_backtester import EventBacktester
from tradefx_bot.core.config import BotSettings, RiskConfig, SnRStrategyParams
from tradefx_bot.core.lock import AccountProcessLock
from tradefx_bot.mt5.connector import MT5Connector
from tradefx_bot.mt5.order_executor import MT5OrderExecutor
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
    settings: BotSettings, symbol: str, initial_balance: float, currency: str = "USD"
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

    bt = EventBacktester(
        strategy=SnRMultiTFStrategy(SnRStrategyParams()),
        risk_config=RiskConfig(est_commission_per_lot=settings.est_commission_per_lot),
        symbol_rule=rules[canonical],
        point=point,
        contract_size=contract_size,
        leverage=leverage,
    )
    res = bt.run(
        htf_df=htf_df,
        ltf_df=ltf_df,
        initial_balance=initial_balance,
        currency=currency,
    )
    print(f"=== TradeFX Backtest Report ({res.canonical_symbol} | {res.strategy_code}) ===")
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


def cmd_demo_smoke_order(settings: BotSettings, symbol: str) -> int:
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
        spec = report.symbols[canonical]
        executor = MT5OrderExecutor(conn, magic_number=settings.mt5_magic_number)
        sl = round(spec.ask - 500 * spec.point, spec.digits)
        tp = round(spec.ask + 1000 * spec.point, spec.digits)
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
        time.sleep(1.0)
        close_res = executor.close_positions_batch(only_bot_magic=True)
        print(f"CLOSE : {close_res}")
        return 0 if close_res.status == "EXECUTED" else 1
    finally:
        conn.shutdown()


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

    p_run = sub.add_parser("run", help="Run Live Bot Daemon connected to MT5 & Supabase Command Bus")
    p_run.add_argument("--once", action="store_true", help="Execute 1 full heartbeat/command cycle and exit")

    p_fetch = sub.add_parser("fetch-data", help="Download True-UTC OHLCV to local .parquet files")
    p_fetch.add_argument("--bars", type=int, default=2000)

    p_bt = sub.add_parser("backtest", help="Run local event-driven backtest + Barakah 50/50 recap")
    p_bt.add_argument("--symbol", default="XAUUSD", help="Canonical symbol (XAUUSD or BTCUSD)")
    p_bt.add_argument("--balance", type=float, default=10_000.0)
    p_bt.add_argument("--currency", default="USD", help="Backtest simulation currency (default USD)")

    p_smoke = sub.add_parser("demo-smoke-order", help="Open & immediately close 0.01 lot DEMO test")
    p_smoke.add_argument("--symbol", default="BTCUSD", help="Symbol to smoke-test (default BTCUSD)")

    args = parser.parse_args(argv)
    settings = BotSettings()

    if args.command == "preflight":
        return cmd_preflight(settings)
    if args.command == "db-migrate":
        return cmd_db_migrate()
    if args.command == "run":
        return cmd_run_worker(settings, once=args.once)
    if args.command == "fetch-data":
        return cmd_fetch_data(settings, bars=args.bars)
    if args.command == "backtest":
        return cmd_backtest(
            settings, symbol=args.symbol, initial_balance=args.balance, currency=args.currency
        )
    if args.command == "demo-smoke-order":
        return cmd_demo_smoke_order(settings, symbol=args.symbol)
    return 1


if __name__ == "__main__":
    sys.exit(main())
