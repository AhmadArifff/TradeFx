"""Pydantic v2 configuration models for TradeFX Bot Engine (Zero Hardcoded Master Data)."""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path
from typing import Literal

from dotenv import dotenv_values
from pydantic import BaseModel, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class SizingMode(StrEnum):
    RISK_PERCENT = "RISK_PERCENT"
    FIXED_LOT = "FIXED_LOT"


class DailyDDBasis(StrEnum):
    EQUITY = "EQUITY"
    BALANCE = "BALANCE"
    MAX_BALANCE_EQUITY = "MAX_BALANCE_EQUITY"


class DDMode(StrEnum):
    STATIC = "STATIC"
    TRAILING_HWM = "TRAILING_HWM"


class BlackoutWindow(BaseModel):
    tz: str = Field(default="UTC", description="IANA timezone name for blackout window")
    start: str = Field(pattern=r"^\d{2}:\d{2}$", description="HH:MM start time")
    end: str = Field(pattern=r"^\d{2}:\d{2}$", description="HH:MM end time")
    reason: str = Field(default="Daily Rollover Spread")


class SymbolSessionRule(BaseModel):
    canonical_symbol: str
    broker_symbol: str
    is_enabled: bool = True
    max_spread_points: int = Field(gt=0)
    max_deviation_points: int = Field(gt=0)
    trade_24_7: bool = False
    allow_weekend: bool = False
    session_asia: bool = False
    session_london: bool = True
    session_new_york: bool = True
    blackout_windows: list[BlackoutWindow] = Field(default_factory=list)
    auto_close_before_swap: bool = False
    swap_close_utc_hhmm: str = Field(default="23:45", pattern=r"^\d{2}:\d{2}$")


class RiskConfig(BaseModel):
    sizing_mode: SizingMode = SizingMode.RISK_PERCENT
    risk_per_trade_pct: float = Field(default=0.50, gt=0.0, le=5.0)
    fixed_lot_size: float = Field(default=0.01, ge=0.01, le=50.0)
    daily_dd_basis: DailyDDBasis = DailyDDBasis.MAX_BALANCE_EQUITY
    dd_mode: DDMode = DDMode.STATIC
    daily_dd_soft_pause_pct: float = Field(default=2.20, gt=0.0, lt=20.0)
    daily_dd_hard_close_pct: float = Field(default=2.70, gt=0.0, le=20.0)
    max_daily_loss_pct: float = Field(default=3.00, gt=0.0, le=20.0)
    max_overall_dd_pct: float = Field(default=8.00, gt=0.0, le=50.0)
    auto_close_on_daily_cb: bool = True
    auto_close_on_overall_cb: bool = True
    max_open_positions: int = Field(default=2, ge=1, le=20)
    max_positions_per_symbol: int = Field(default=1, ge=1)
    max_total_open_risk_pct: float = Field(default=6.0, gt=0.0, le=20.0)
    min_rr_ratio: float = Field(default=2.00, ge=1.0, le=10.0)
    max_margin_usage_pct: float = Field(default=50.0, ge=5.0, le=90.0)
    min_margin_level_pct: float = Field(default=300.0, ge=150.0)
    est_commission_per_lot: float = Field(default=0.0, ge=0.0)

    @model_validator(mode="after")
    def validate_thresholds(self) -> RiskConfig:
        if self.daily_dd_hard_close_pct <= self.daily_dd_soft_pause_pct:
            raise ValueError("daily_dd_hard_close_pct must be > daily_dd_soft_pause_pct")
        if self.max_daily_loss_pct < self.daily_dd_hard_close_pct:
            raise ValueError("max_daily_loss_pct must be >= daily_dd_hard_close_pct")
        if self.max_overall_dd_pct < self.max_daily_loss_pct:
            raise ValueError("max_overall_dd_pct must be >= max_daily_loss_pct")
        if self.max_positions_per_symbol > self.max_open_positions:
            raise ValueError("max_positions_per_symbol must be <= max_open_positions")
        return self


TimeframeCode = Literal["M1", "M3", "M5", "M15", "M30", "H1", "H4", "D1"]

ALL_TIMEFRAMES: tuple[TimeframeCode, ...] = ("M1", "M3", "M5", "M15", "M30", "H1", "H4", "D1")
TIMEFRAME_MINUTES: dict[str, int] = {
    "M1": 1,
    "M3": 3,
    "M5": 5,
    "M15": 15,
    "M30": 30,
    "H1": 60,
    "H4": 240,
    "D1": 1440,
}


def timeframe_to_minutes(tf: str, default: int = 15) -> int:
    return TIMEFRAME_MINUTES.get(tf.upper(), default)


class SnRStrategyParams(BaseModel):
    htf_timeframe: TimeframeCode = "H1"
    ltf_timeframe: TimeframeCode = "M15"
    fractal_period: int = Field(default=3, ge=2, le=10)
    min_zone_touches: int = Field(default=2, ge=1, le=6)
    zone_padding_atr_mult: float = Field(default=0.25, gt=0.05, le=2.0)
    sl_buffer_atr_mult: float = Field(default=0.30, gt=0.05, le=3.0)
    min_candle_atr_mult: float = Field(default=0.20, ge=0.05, le=2.0)
    use_htf_ema_filter: bool = True
    htf_ema_period: int = Field(default=50, ge=10, le=200)
    max_trades_per_zone: int = Field(default=1, ge=1, le=5)
    cooldown_bars_after_sl: int = Field(default=4, ge=0, le=50)
    min_rr_ratio: float = Field(default=2.0, ge=1.0, le=10.0)

    @model_validator(mode="after")
    def validate_tf_order(self) -> SnRStrategyParams:
        if timeframe_to_minutes(self.htf_timeframe) < timeframe_to_minutes(self.ltf_timeframe):
            raise ValueError("htf_timeframe must be >= ltf_timeframe")
        return self


class SnDStrategyParams(BaseModel):
    htf_timeframe: TimeframeCode = "H1"
    ltf_timeframe: TimeframeCode = "M15"
    base_body_max_atr_mult: float = Field(default=0.70, gt=0.1, le=2.0)
    impulse_body_atr_mult: float = Field(default=1.20, gt=0.3, le=5.0)
    max_zone_age_htf_bars: int = Field(default=80, ge=10, le=300)
    sl_buffer_atr_mult: float = Field(default=1.00, gt=0.1, le=4.0)
    min_sl_atr_mult: float = Field(default=1.00, ge=0.2, le=5.0)
    min_candle_atr_mult: float = Field(default=0.20, ge=0.05, le=2.0)
    require_pattern: bool = True
    use_htf_ema_filter: bool = True
    htf_ema_period: int = Field(default=50, ge=10, le=200)
    max_trades_per_zone: int = Field(default=1, ge=1, le=5)
    cooldown_bars_after_sl: int = Field(default=4, ge=0, le=50)
    min_rr_ratio: float = Field(default=2.0, ge=1.0, le=10.0)

    @model_validator(mode="after")
    def validate_tf_order(self) -> SnDStrategyParams:
        if timeframe_to_minutes(self.htf_timeframe) < timeframe_to_minutes(self.ltf_timeframe):
            raise ValueError("htf_timeframe must be >= ltf_timeframe")
        return self


class SMCStrategyParams(BaseModel):
    htf_timeframe: TimeframeCode = "H1"
    ltf_timeframe: TimeframeCode = "M15"
    fractal_period: int = Field(default=3, ge=2, le=10)
    fvg_min_gap_atr_mult: float = Field(default=0.25, gt=0.05, le=2.0)
    max_fvg_age_htf_bars: int = Field(default=60, ge=10, le=300)
    require_bos: bool = True
    require_sweep: bool = False
    sweep_lookback_ltf: int = Field(default=12, ge=3, le=60)
    sl_buffer_atr_mult: float = Field(default=1.00, gt=0.1, le=4.0)
    min_sl_atr_mult: float = Field(default=1.00, ge=0.2, le=5.0)
    min_candle_atr_mult: float = Field(default=0.20, ge=0.05, le=2.0)
    use_htf_ema_filter: bool = False
    htf_ema_period: int = Field(default=50, ge=10, le=200)
    max_trades_per_zone: int = Field(default=1, ge=1, le=5)
    cooldown_bars_after_sl: int = Field(default=4, ge=0, le=50)
    min_rr_ratio: float = Field(default=2.0, ge=1.0, le=10.0)

    @model_validator(mode="after")
    def validate_tf_order(self) -> SMCStrategyParams:
        if timeframe_to_minutes(self.htf_timeframe) < timeframe_to_minutes(self.ltf_timeframe):
            raise ValueError("htf_timeframe must be >= ltf_timeframe")
        return self


class CharityBucket(BaseModel):
    code: str
    name: str
    allocation_pct: float = Field(gt=0.0, le=100.0)
    priority_order: int = Field(ge=1)
    dalil_reference: str


class ProfitSharingConfig(BaseModel):
    is_enabled: bool = True
    owner_share_pct: float = Field(default=50.0, ge=0.0, le=100.0)
    charity_share_pct: float = Field(default=50.0, ge=0.0, le=100.0)
    buckets: list[CharityBucket] = Field(default_factory=lambda: default_charity_buckets())

    @model_validator(mode="after")
    def validate_split(self) -> ProfitSharingConfig:
        if round(self.owner_share_pct + self.charity_share_pct, 2) != 100.0:
            raise ValueError("owner_share_pct + charity_share_pct must equal 100.0")
        bucket_total = round(sum(b.allocation_pct for b in self.buckets), 2)
        if self.buckets and bucket_total != 100.0:
            raise ValueError(f"Charity buckets must sum to 100.0, got {bucket_total}")
        return self


def default_charity_buckets() -> list[CharityBucket]:
    """5 Pos Penyaluran berbasis urutan QS. Al-Baqarah: 215 & Hadits Shahih."""
    return [
        CharityBucket(
            code="PARENTS_KIN",
            name="Orang Tua & Kerabat Dekat",
            allocation_pct=25.0,
            priority_order=1,
            dalil_reference="QS. Al-Baqarah: 215; HR. Bukhari 1427 & 1461",
        ),
        CharityBucket(
            code="POOR_WIDOWS",
            name="Fakir, Miskin & Janda Dhuafa",
            allocation_pct=30.0,
            priority_order=2,
            dalil_reference="QS. Al-Baqarah: 215; QS. At-Taubah: 60; HR. Bukhari 5353",
        ),
        CharityBucket(
            code="ORPHANS_EDU",
            name="Anak Yatim & Pendidikan / Ilmu",
            allocation_pct=25.0,
            priority_order=3,
            dalil_reference="QS. Al-Baqarah: 215; HR. Bukhari 5304; HR. Muslim 1631",
        ),
        CharityBucket(
            code="JARIYAH_WAQF",
            name="Sedekah Jariyah & Wakaf Produktif",
            allocation_pct=15.0,
            priority_order=4,
            dalil_reference="HR. Muslim 1631",
        ),
        CharityBucket(
            code="EMERGENCY_TRAVELER",
            name="Darurat & Ibnu Sabil",
            allocation_pct=5.0,
            priority_order=5,
            dalil_reference="QS. Al-Baqarah: 215",
        ),
    ]


class BotSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    log_level: str = "INFO"
    engine_version: str = "0.1.0"

    supabase_enabled: bool = False
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    tradefx_account_id: str = "local-demo"

    mt5_terminal_path: str = r"C:\Program Files\MetaTrader 5\terminal64.exe"
    mt5_login: int = 0
    mt5_password: str = ""
    mt5_server: str = ""
    mt5_account_type: Literal["DEMO", "LIVE", "PROP_FIRM"] = "DEMO"
    mt5_account_currency: str = "USD"
    mt5_magic_number: int = 8801

    broker_server_tz: str = "UTC"
    daily_reset_tz: str = "UTC"
    mt5_symbol_xauusd: str = "XAUUSDm"
    mt5_symbol_btcusd: str = "BTCUSDm"
    est_commission_per_lot: float = 0.0

    telegram_enabled: bool = False
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""

    news_filter_enabled: bool = True
    news_before_minutes: int = 30
    news_after_minutes: int = 30

    data_dir: Path = Path("data")

    @model_validator(mode="after")
    def fallback_root_env_secrets(self) -> BotSettings:
        """If bot-engine/.env still has placeholder service_role, inherit from monorepo root .env."""
        def _is_valid_service_key(val: str) -> bool:
            cleaned = val.strip()
            if not cleaned or cleaned.startswith(("CHANGE_ME", "PENDING_", "REPLACE_", "YOUR_")):
                return False
            return cleaned.startswith(("eyJ", "sb_secret_"))

        if not _is_valid_service_key(self.supabase_service_role_key):
            # Walk up to monorepo root (apps/bot-engine/src/tradefx_bot/core/config.py -> parents[5])
            candidates = [
                Path(__file__).resolve().parents[5] / ".env",
                Path.cwd().parent.parent / ".env",
            ]
            for root_env in candidates:
                if root_env.exists():
                    root_vals = dotenv_values(root_env)
                    root_key = str(root_vals.get("SUPABASE_SERVICE_ROLE_KEY") or "").strip()
                    if _is_valid_service_key(root_key):
                        self.supabase_service_role_key = root_key
                    root_url = str(root_vals.get("SUPABASE_URL") or "").strip()
                    if (not self.supabase_url) and root_url:
                        self.supabase_url = root_url
                    if _is_valid_service_key(self.supabase_service_role_key):
                        break
        return self

    def default_symbol_rules(self) -> dict[str, SymbolSessionRule]:
        return {
            "XAUUSD": SymbolSessionRule(
                canonical_symbol="XAUUSD",
                broker_symbol=self.mt5_symbol_xauusd,
                max_spread_points=350,  # Exness XAUUSDm is 3-digit (point=0.001 -> 350pt = $0.35)
                max_deviation_points=300,
                trade_24_7=False,
                allow_weekend=False,
                session_asia=False,
                session_london=True,
                session_new_york=True,
                blackout_windows=[
                    BlackoutWindow(
                        tz="UTC",
                        start="21:00",
                        end="22:15",
                        reason="Gold Daily Rollover Wide Spread",
                    )
                ],
            ),
            "BTCUSD": SymbolSessionRule(
                canonical_symbol="BTCUSD",
                broker_symbol=self.mt5_symbol_btcusd,
                max_spread_points=1500,  # Exness BTCUSDm is 2-digit (point=0.01 -> 1500pt = $15.00)
                max_deviation_points=500,
                trade_24_7=True,
                allow_weekend=True,
                session_asia=True,
                session_london=True,
                session_new_york=True,
                blackout_windows=[],
                auto_close_before_swap=True,  # Protects against non-zero BTC swap_long rollover
                swap_close_utc_hhmm="23:45",
            ),
        }
