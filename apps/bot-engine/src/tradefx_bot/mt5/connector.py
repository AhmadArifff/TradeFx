"""Windows-native MetaTrader 5 connector, Preflight verifier, and SymbolNormalizer."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from tradefx_bot.core.config import BotSettings
from tradefx_bot.sessions.utc_and_session import UTCNormalizer

# Standard MT5 constants duplicated here so unit tests run cleanly without importing MT5 C-ext
MT5_MARGIN_MODE_RETAIL_NETTING = 0
MT5_MARGIN_MODE_EXCHANGE = 1
MT5_MARGIN_MODE_RETAIL_HEDGING = 2

MT5_ORDER_FILLING_FOK = 0
MT5_ORDER_FILLING_IOC = 1
MT5_ORDER_FILLING_RETURN = 2

# Symbol filling_mode bitmask flags from MT5 documentation
SYMBOL_FILLING_FOK_MASK = 1
SYMBOL_FILLING_IOC_MASK = 2


def resolve_filling_mode(filling_mode_bitmask: int) -> int:
    """Deterministically negotiates MT5 order type_filling from symbol_info.filling_mode."""
    if filling_mode_bitmask & SYMBOL_FILLING_IOC_MASK:
        return MT5_ORDER_FILLING_IOC
    if filling_mode_bitmask & SYMBOL_FILLING_FOK_MASK:
        return MT5_ORDER_FILLING_FOK
    return MT5_ORDER_FILLING_RETURN


@dataclass(frozen=True)
class SymbolSpec:
    canonical_symbol: str
    broker_symbol: str
    digits: int
    point: float
    spread_points: int
    bid: float
    ask: float
    volume_min: float
    volume_max: float
    volume_step: float
    trade_stops_level: int
    trade_freeze_level: int
    filling_mode: int
    filling_mode_name: str
    contract_size: float
    swap_mode: int
    swap_long: float
    swap_short: float


@dataclass(frozen=True)
class AccountSnapshot:
    login: int
    server: str
    currency: str
    balance: float
    equity: float
    margin: float
    free_margin: float
    margin_level: float | None
    leverage: int
    margin_mode: int
    trade_allowed_terminal: bool
    trade_expert_account: bool
    algo_trading_allowed: bool


@dataclass
class PreflightReport:
    ok: bool
    account: AccountSnapshot | None = None
    symbols: dict[str, SymbolSpec] = field(default_factory=dict)
    server_offset_seconds: int = 0
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class MT5Connector:
    """Wraps MetaTrader5 IPC with strict Preflight checks (1 OS Process = 1 MT5 Terminal)."""

    TIMEFRAME_NAMES = ("M1", "M5", "M15", "M30", "H1", "H4", "D1")

    def __init__(self, settings: BotSettings, mt5_module: Any | None = None) -> None:
        self.settings = settings
        self._mt5 = mt5_module
        self._connected = False

    def _get_mt5(self) -> Any:
        if self._mt5 is None:
            import MetaTrader5 as mt5

            self._mt5 = mt5
        return self._mt5

    def connect(self) -> bool:
        mt5 = self._get_mt5()
        kwargs: dict[str, Any] = {}
        if self.settings.mt5_terminal_path:
            kwargs["path"] = self.settings.mt5_terminal_path
        # Only pass credentials if password is provided (not placeholder), else attach to logged-in terminal
        if (
            self.settings.mt5_login > 0
            and self.settings.mt5_password
            and not self.settings.mt5_password.startswith("CHANGE_ME")
            and self.settings.mt5_server
        ):
            kwargs["login"] = self.settings.mt5_login
            kwargs["password"] = self.settings.mt5_password
            kwargs["server"] = self.settings.mt5_server

        initialized = mt5.initialize(**kwargs)
        if not initialized:
            err = mt5.last_error()
            raise ConnectionError(f"MT5 initialize failed: {err}")
        self._connected = True
        return True

    def shutdown(self) -> None:
        if self._connected and self._mt5 is not None:
            self._mt5.shutdown()
            self._connected = False

    def get_account_snapshot(self) -> AccountSnapshot:
        mt5 = self._get_mt5()
        acc = mt5.account_info()
        term = mt5.terminal_info()
        if acc is None or term is None:
            raise RuntimeError(f"Cannot read MT5 account/terminal info: {mt5.last_error()}")

        trade_allowed_terminal = bool(getattr(term, "trade_allowed", False))
        trade_expert_account = bool(getattr(acc, "trade_expert", False))
        margin_level = float(acc.margin_level) if getattr(acc, "margin", 0.0) > 0 else None

        return AccountSnapshot(
            login=int(acc.login),
            server=str(acc.server),
            currency=str(acc.currency),
            balance=float(acc.balance),
            equity=float(acc.equity),
            margin=float(acc.margin),
            free_margin=float(acc.margin_free),
            margin_level=margin_level,
            leverage=int(acc.leverage),
            margin_mode=int(acc.margin_mode),
            trade_allowed_terminal=trade_allowed_terminal,
            trade_expert_account=trade_expert_account,
            algo_trading_allowed=trade_allowed_terminal and trade_expert_account,
        )

    def inspect_symbol(self, canonical_symbol: str, broker_symbol: str) -> SymbolSpec:
        mt5 = self._get_mt5()
        if not mt5.symbol_select(broker_symbol, True):
            raise RuntimeError(f"Failed to select symbol {broker_symbol} in Market Watch")
        info = mt5.symbol_info(broker_symbol)
        tick = mt5.symbol_info_tick(broker_symbol)
        if info is None or tick is None:
            raise RuntimeError(f"Cannot load symbol_info/tick for {broker_symbol}")

        fill = resolve_filling_mode(int(info.filling_mode))
        fill_name = {
            MT5_ORDER_FILLING_FOK: "FOK",
            MT5_ORDER_FILLING_IOC: "IOC",
            MT5_ORDER_FILLING_RETURN: "RETURN",
        }[fill]

        return SymbolSpec(
            canonical_symbol=canonical_symbol,
            broker_symbol=broker_symbol,
            digits=int(info.digits),
            point=float(info.point),
            spread_points=int(info.spread),
            bid=float(tick.bid),
            ask=float(tick.ask),
            volume_min=float(info.volume_min),
            volume_max=float(info.volume_max),
            volume_step=float(info.volume_step),
            trade_stops_level=int(info.trade_stops_level),
            trade_freeze_level=int(info.trade_freeze_level),
            filling_mode=fill,
            filling_mode_name=fill_name,
            contract_size=float(info.trade_contract_size),
            swap_mode=int(getattr(info, "swap_mode", 0)),
            swap_long=float(getattr(info, "swap_long", 0.0)),
            swap_short=float(getattr(info, "swap_short", 0.0)),
        )

    def run_preflight(self) -> PreflightReport:
        """Executes mandatory PREFLIGHT_RECONCILE checks before entering RUNNING."""
        report = PreflightReport(ok=True)
        acc = self.get_account_snapshot()
        report.account = acc

        if self.settings.mt5_login > 0 and acc.login != self.settings.mt5_login:
            report.ok = False
            report.errors.append(
                f"Account login mismatch: MT5 has {acc.login}, expected {self.settings.mt5_login}"
            )
        if self.settings.mt5_server and acc.server != self.settings.mt5_server:
            report.ok = False
            report.errors.append(
                f"Server mismatch: MT5 has '{acc.server}', expected '{self.settings.mt5_server}'"
            )
        if acc.margin_mode != MT5_MARGIN_MODE_RETAIL_HEDGING:
            report.ok = False
            report.errors.append(
                f"Account margin_mode={acc.margin_mode} is not HEDGING (MVP requires HEDGING=2)"
            )
        if not acc.algo_trading_allowed:
            report.warnings.append(
                "Algo Trading is DISABLED in MT5 terminal/account (would trigger retcode 10027)"
            )
        if acc.balance <= 0:
            report.warnings.append(
                f"Account balance is {acc.balance:.2f} {acc.currency} (top up demo balance before order tests)"
            )

        rules = self.settings.default_symbol_rules()
        utc_now = time.time()
        fresh_offsets: list[tuple[float, int]] = []
        for canonical, rule in rules.items():
            try:
                spec = self.inspect_symbol(canonical, rule.broker_symbol)
                report.symbols[canonical] = spec
                mt5 = self._get_mt5()
                tick = mt5.symbol_info_tick(rule.broker_symbol)
                if tick is not None and getattr(tick, "time", 0) > 0:
                    cand_offset = UTCNormalizer.infer_offset_seconds(float(tick.time), utc_now)
                    # Valid world timezone offsets are strictly within [-12h, +14h].
                    # Closed markets (e.g. XAUUSD on weekends/holidays) have stale ticks -> ignore.
                    if -43_200 <= cand_offset <= 50_400:
                        fresh_offsets.append((float(tick.time), cand_offset))
                if spec.swap_mode != 0 and (spec.swap_long != 0 or spec.swap_short != 0):
                    report.warnings.append(
                        f"{spec.broker_symbol} shows non-zero swap config "
                        f"(long={spec.swap_long}, short={spec.swap_short}); verify Swap-Free status!"
                    )
            except Exception as exc:  # noqa: BLE001
                report.ok = False
                report.errors.append(f"Symbol {canonical} ({rule.broker_symbol}) failed: {exc}")

        if fresh_offsets:
            # Pick offset from the freshest tick (e.g. 24/7 BTCUSDm when Gold is closed)
            fresh_offsets.sort(key=lambda item: item[0], reverse=True)
            report.server_offset_seconds = fresh_offsets[0][1]
        else:
            # Fallback to configured broker_server_tz offset when all markets are closed
            tz_offset = datetime.now(UTCNormalizer(self.settings.broker_server_tz).broker_tz).utcoffset()
            report.server_offset_seconds = int(tz_offset.total_seconds()) if tz_offset else 0
        return report

    def calc_profit(
        self, side: str, broker_symbol: str, volume: float, open_price: float, close_price: float
    ) -> float:
        mt5 = self._get_mt5()
        order_type = mt5.ORDER_TYPE_BUY if side.upper() == "BUY" else mt5.ORDER_TYPE_SELL
        val = mt5.order_calc_profit(order_type, broker_symbol, volume, open_price, close_price)
        if val is None:
            raise RuntimeError(f"order_calc_profit failed for {broker_symbol}: {mt5.last_error()}")
        return float(val)

    def calc_margin(self, side: str, broker_symbol: str, volume: float, price: float) -> float:
        mt5 = self._get_mt5()
        order_type = mt5.ORDER_TYPE_BUY if side.upper() == "BUY" else mt5.ORDER_TYPE_SELL
        val = mt5.order_calc_margin(order_type, broker_symbol, volume, price)
        if val is None:
            raise RuntimeError(f"order_calc_margin failed for {broker_symbol}: {mt5.last_error()}")
        return float(val)

    def fetch_ohlcv_utc(
        self,
        broker_symbol: str,
        timeframe_name: str,
        bars: int = 2000,
        server_offset_seconds: int = 0,
        include_forming_bar: bool = False,
    ) -> pd.DataFrame:
        """Downloads OHLCV bars from MT5 (default pos=1 strict closed-candle; pos=0 optional for chart)."""
        mt5 = self._get_mt5()
        tf_attr = f"TIMEFRAME_{timeframe_name.upper()}"
        tf_val = getattr(mt5, tf_attr, None)
        if tf_val is None:
            raise ValueError(f"Unsupported MT5 timeframe: {timeframe_name}")

        if not mt5.symbol_select(broker_symbol, True):
            raise RuntimeError(f"Cannot select symbol {broker_symbol}")

        # pos=1 excludes currently forming open bar (strict anti-repaint); pos=0 includes live bar for visual chart
        start_pos = 0 if include_forming_bar else 1
        rates = mt5.copy_rates_from_pos(broker_symbol, tf_val, start_pos, bars)
        if rates is None or len(rates) == 0:
            raise RuntimeError(f"No historical rates for {broker_symbol} {timeframe_name}")

        df = pd.DataFrame(rates)
        normalizer = UTCNormalizer(self.settings.broker_server_tz)
        df["time"] = normalizer.normalize_series_from_offset(df["time"], server_offset_seconds)
        df = df.sort_values("time").drop_duplicates(subset=["time"]).reset_index(drop=True)
        return df[["time", "open", "high", "low", "close", "tick_volume", "spread", "real_volume"]]

    def save_ohlcv_parquet(
        self, df: pd.DataFrame, canonical_symbol: str, timeframe_name: str
    ) -> Path:
        out_dir = self.settings.data_dir / "ohlcv"
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / f"{canonical_symbol.upper()}_{timeframe_name.upper()}.parquet"
        df.to_parquet(path, index=False)
        return path

    @staticmethod
    def now_utc() -> datetime:
        return datetime.now(UTC)
