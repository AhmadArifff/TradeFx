# Database Schema & Security Specification: TradeFX

- **Versi:** 1.2.0 (Production-Hardened + Barakah 50/50 Journal)
- **Tanggal:** 2026-12-26
- **Database Engine:** PostgreSQL 15+ (Supabase Free Tier: 500 MB Storage, 2M Realtime Msg/bln, 5 GB Egress/bln)
- **Prinsip Utama:**
  1. **Zero Hardcoded Master Data:** Strategi, simbol, sesi, *deviation*, spread, dan aturan risiko dinamis di DB.
  2. **Separation of Config vs Runtime Accounting:** Frontend hanya boleh mengubah tabel konfigurasi; angka akuntansi runtime (`high_water_mark`, `daily_start_equity`, `trades`, `bot_heartbeats`) bersifat **read-only bagi client** (write hanya oleh Bot Engine via `service_role`).
  3. **Zero Raw OHLCV in Cloud DB:** Data candle historis disimpan lokal (`.parquet` True UTC) di `apps/bot-engine`.

---

## 1. Entity Relationship Diagram (ERD)

```mermaid
erDiagram
    AUTH_USERS ||--o{ TRADING_ACCOUNTS : "owns"
    AUTH_USERS ||--o{ USER_PREFERENCES : "has"
    STRATEGY_CATALOG ||--o{ BOT_CONFIGS : "defines"
    TRADING_ACCOUNTS ||--|| BOT_CONFIGS : "configured_by"
    TRADING_ACCOUNTS ||--|| ACCOUNT_RUNTIME_STATE : "tracks_runtime"
    TRADING_ACCOUNTS ||--o{ SYMBOL_SESSION_RULES : "filters"
    TRADING_ACCOUNTS ||--|| BOT_HEARTBEATS : "reports"
    TRADING_ACCOUNTS ||--o{ BOT_COMMANDS : "receives"
    TRADING_ACCOUNTS ||--o{ TRADES : "executes"
    TRADING_ACCOUNTS ||--o{ EQUITY_SNAPSHOTS : "records"
    STRATEGY_CATALOG ||--o{ BACKTEST_RUNS : "evaluated_in"
    TRADING_ACCOUNTS ||--o{ ALERT_LOGS : "emits"

    TRADING_ACCOUNTS {
        uuid id PK
        uuid owner_id FK
        text label
        text broker_name
        bigint mt5_login
        text mt5_server
        text account_type
        text margin_mode
        text daily_dd_basis
        text broker_server_tz
        boolean safe_boot_paused
    }

    ACCOUNT_RUNTIME_STATE {
        uuid account_id PK
        uuid owner_id FK
        numeric high_water_mark
        numeric daily_start_balance
        numeric daily_start_equity
        date daily_reset_date
        jsonb last_processed_bars
        timestamptz updated_at
    }

    BOT_CONFIGS {
        uuid id PK
        uuid account_id FK
        text strategy_code FK
        boolean is_running
        boolean circuit_breaker_tripped
        numeric risk_per_trade_pct
        numeric daily_dd_soft_pause_pct
        numeric max_daily_loss_pct
        numeric max_overall_dd_pct
        numeric max_margin_usage_pct
        numeric min_margin_level_pct
        jsonb strategy_params
    }

    SYMBOL_SESSION_RULES {
        uuid id PK
        uuid account_id FK
        text canonical_symbol
        text broker_symbol
        int max_spread_points
        int max_deviation_points
        boolean trade_24_7
        boolean allow_weekend
        jsonb blackout_windows
    }

    BOT_HEARTBEATS {
        uuid account_id PK
        uuid owner_id FK
        uuid instance_id
        timestamptz lease_expires_at
        text bot_state
        boolean mt5_connected
        boolean algo_trading_allowed
        numeric equity
        numeric daily_dd_used_pct
        numeric cpu_mem_mb
        jsonb live_spreads
        timestamptz last_seen_at
    }

    BOT_COMMANDS {
        uuid id PK
        uuid account_id FK
        uuid idempotency_key UK
        text command_type
        text status
        uuid claimed_by
        jsonb result_payload
        timestamptz expires_at
        timestamptz created_at
    }

    TRADES {
        uuid id PK
        uuid account_id FK
        bigint mt5_position_id
        bigint entry_deal_ticket
        int magic_number
        text canonical_symbol
        text side
        numeric volume
        numeric net_profit
        smallint mt5_close_reason_code
        jsonb close_deals_json
        text status
    }
```

---

## 2. Spesifikasi Tabel Inti (DDL Reference)

### 2.1 `user_preferences`
Menyimpan preferensi UI lintas perangkat (Web Nuxt & Flutter Android).
- `user_id` (`uuid PK`, FK `auth.users(id) ON DELETE CASCADE`)
- `active_theme` (`text NOT NULL DEFAULT 'pixel' CHECK (active_theme IN ('pixel', 'dark', 'fintech'))`)
- `display_timezone` (`text NOT NULL DEFAULT 'Asia/Jakarta'`, untuk tampilan Trade Journal)
- `default_account_id` (`uuid NULL`, FK `trading_accounts(id) ON DELETE SET NULL`)
- `telegram_alerts_enabled` (`boolean NOT NULL DEFAULT true`)
- `updated_at` (`timestamptz NOT NULL DEFAULT now()`)

### 2.2 `trading_accounts`
Metadata statis/konfigurasi akun MT5 (Demo, Live, Prop-Firm). **Password MT5 dilarang disimpan di database.**
- `id` (`uuid PK DEFAULT gen_random_uuid()`)
- `owner_id` (`uuid NOT NULL`, FK `auth.users(id)`)
- `label` (`text NOT NULL`)
- `broker_name` (`text NOT NULL`)
- `mt5_login` (`bigint NOT NULL`)
- `mt5_server` (`text NOT NULL`)
- `account_type` (`text NOT NULL CHECK (account_type IN ('DEMO', 'LIVE', 'PROP_FIRM'))`)
- `margin_mode` (`text NOT NULL DEFAULT 'HEDGING' CHECK (margin_mode IN ('HEDGING'))`, MVP khusus Hedging)
- `account_currency` (`text NOT NULL DEFAULT 'USD'`)
- `magic_number` (`integer NOT NULL DEFAULT 8801 CHECK (magic_number > 0)`)
- `initial_balance` (`numeric(14,2) NOT NULL CHECK (initial_balance > 0)`)
- `daily_reset_tz` (`text NOT NULL DEFAULT 'Etc/GMT-2'`, zona reset harian prop-firm/broker)
- `broker_server_tz` (`text NOT NULL DEFAULT 'Etc/GMT-2'`, fallback normalisasi waktu candle ke True UTC)
- `daily_dd_basis` (`text NOT NULL DEFAULT 'MAX_BALANCE_EQUITY' CHECK (daily_dd_basis IN ('EQUITY', 'BALANCE', 'MAX_BALANCE_EQUITY'))`)
- `dd_mode` (`text NOT NULL DEFAULT 'STATIC' CHECK (dd_mode IN ('STATIC', 'TRAILING_HWM'))`)
- `safe_boot_paused` (`boolean NOT NULL DEFAULT true`, bertahan di `PAUSED` setelah reboot untuk akun Live/Prop-Firm)
- `is_active` (`boolean NOT NULL DEFAULT true`)
- `created_at` (`timestamptz NOT NULL DEFAULT now()`)
- **Unique Constraint:** `UNIQUE (owner_id, mt5_login, mt5_server)`

### 2.3 `account_runtime_state` (Read-Only bagi Frontend, Bot-Only Write)
Memisahkan state akuntansi kritis dari `trading_accounts` agar tidak bisa tertimpa oleh client.
- `account_id` (`uuid PK`, FK `trading_accounts(id) ON DELETE CASCADE`)
- `owner_id` (`uuid NOT NULL`, FK `auth.users(id)`)
- `high_water_mark` (`numeric(14,2) NOT NULL`)
- `daily_start_balance` (`numeric(14,2) NOT NULL`)
- `daily_start_equity` (`numeric(14,2) NOT NULL`)
- `daily_reset_date` (`date NOT NULL`, acuan deteksi pergantian hari saat downtime/reboot)
- `last_processed_bars` (`jsonb NOT NULL DEFAULT '{}'::jsonb`, contoh: `{"XAUUSD:M15": "2026-12-24T08:00:00Z"}`)
- `updated_at` (`timestamptz NOT NULL DEFAULT now()`)

### 2.4 `strategy_catalog`
Master data strategi modular (memudahkan penambahan `SND_V1` & `SMC_V1` pasca-MVP).
- `code` (`text PK`, contoh: `'SNR_MULTI_TF_V1'`)
- `name` (`text NOT NULL`)
- `version` (`text NOT NULL`)
- `description` (`text NOT NULL`)
- `default_params` (`jsonb NOT NULL`)
- `is_enabled` (`boolean NOT NULL DEFAULT true`)
- `created_at` (`timestamptz NOT NULL DEFAULT now()`)

**Default `default_params` untuk `SNR_MULTI_TF_V1`:**
```json
{
  "htf_timeframe": "H1",
  "ltf_timeframe": "M15",
  "fractal_period": 3,
  "min_zone_touches": 2,
  "zone_padding_atr_mult": 0.25,
  "sl_buffer_atr_mult": 0.30,
  "min_candle_atr_mult": 0.20,
  "use_htf_ema_filter": true,
  "htf_ema_period": 50,
  "max_trades_per_zone": 1,
  "cooldown_bars_after_sl": 4
}
```

### 2.5 `bot_configs`
Konfigurasi dinamis 1-to-1 per akun dengan `CHECK` constraints ketat (profil default **Konservatif Prop-Firm Friendly**).
- `id` (`uuid PK DEFAULT gen_random_uuid()`)
- `account_id` (`uuid NOT NULL UNIQUE`, FK `trading_accounts(id) ON DELETE CASCADE`)
- `owner_id` (`uuid NOT NULL`, FK `auth.users(id)`)
- `strategy_code` (`text NOT NULL`, FK `strategy_catalog(code)`)
- `is_running` (`boolean NOT NULL DEFAULT false`)
- `circuit_breaker_tripped` (`boolean NOT NULL DEFAULT false`, diproteksi trigger agar client tidak bisa reset langsung tanpa command `RESET_CB`)
- `circuit_breaker_reason` (`text NULL`, diproteksi trigger bot-only)
- `sizing_mode` (`text NOT NULL DEFAULT 'RISK_PERCENT' CHECK (sizing_mode IN ('RISK_PERCENT', 'FIXED_LOT'))`)
- `risk_per_trade_pct` (`numeric(5,2) NOT NULL DEFAULT 0.50 CHECK (risk_per_trade_pct > 0 AND risk_per_trade_pct <= 5.00)`)
- `fixed_lot_size` (`numeric(6,2) NOT NULL DEFAULT 0.01 CHECK (fixed_lot_size >= 0.01 AND fixed_lot_size <= 50.00)`)
- `daily_dd_soft_pause_pct` (`numeric(5,2) NOT NULL DEFAULT 2.20 CHECK (daily_dd_soft_pause_pct > 0)`)
- `daily_dd_hard_close_pct` (`numeric(5,2) NOT NULL DEFAULT 2.70 CHECK (daily_dd_hard_close_pct > daily_dd_soft_pause_pct)`)
- `max_daily_loss_pct` (`numeric(5,2) NOT NULL DEFAULT 3.00 CHECK (max_daily_loss_pct >= daily_dd_hard_close_pct AND max_daily_loss_pct <= 20.00)`)
- `max_overall_dd_pct` (`numeric(5,2) NOT NULL DEFAULT 8.00 CHECK (max_overall_dd_pct >= max_daily_loss_pct AND max_overall_dd_pct <= 50.00)`)
- `auto_close_on_daily_cb` (`boolean NOT NULL DEFAULT true`)
- `auto_close_on_overall_cb` (`boolean NOT NULL DEFAULT true`)
- `max_open_positions` (`integer NOT NULL DEFAULT 2 CHECK (max_open_positions BETWEEN 1 AND 20)`)
- `max_positions_per_symbol` (`integer NOT NULL DEFAULT 1 CHECK (max_positions_per_symbol >= 1 AND max_positions_per_symbol <= max_open_positions)`)
- `min_rr_ratio` (`numeric(4,2) NOT NULL DEFAULT 2.00 CHECK (min_rr_ratio >= 1.00 AND min_rr_ratio <= 10.00)`)
- `max_margin_usage_pct` (`numeric(5,2) NOT NULL DEFAULT 50.00 CHECK (max_margin_usage_pct BETWEEN 5.00 AND 90.00)`)
- `min_margin_level_pct` (`numeric(6,2) NOT NULL DEFAULT 300.00 CHECK (min_margin_level_pct >= 150.00)`)
- `est_commission_per_lot_usd` (`numeric(8,2) NOT NULL DEFAULT 7.00 CHECK (est_commission_per_lot_usd >= 0)`)
- `strategy_params` (`jsonb NOT NULL DEFAULT '{}'::jsonb`, divalidasi ulang via Pydantic v2 di Python)
- `config_version` (`integer NOT NULL DEFAULT 1`)
- `updated_at` (`timestamptz NOT NULL DEFAULT now()`)

### 2.6 `symbol_session_rules`
Aturan per simbol (**XAUUSD** vs **BTCUSD**) tanpa hardcode.
- `id` (`uuid PK DEFAULT gen_random_uuid()`)
- `account_id` (`uuid NOT NULL`, FK `trading_accounts(id) ON DELETE CASCADE`)
- `owner_id` (`uuid NOT NULL`, FK `auth.users(id)`)
- `canonical_symbol` (`text NOT NULL`, contoh: `'XAUUSD'`, `'BTCUSD'`)
- `broker_symbol` (`text NOT NULL`, contoh: `'XAUUSDm'`, `'BTCUSD.raw'`)
- `is_enabled` (`boolean NOT NULL DEFAULT true`)
- `max_spread_points` (`integer NOT NULL CHECK (max_spread_points > 0)`)
- `max_deviation_points` (`integer NOT NULL CHECK (max_deviation_points > 0)`, contoh: `30` untuk XAUUSD, `300` untuk BTCUSD)
- `trade_24_7` (`boolean NOT NULL DEFAULT false`)
- `allow_weekend` (`boolean NOT NULL DEFAULT false`)
- `session_asia` (`boolean NOT NULL DEFAULT false`)
- `session_london` (`boolean NOT NULL DEFAULT true`)
- `session_new_york` (`boolean NOT NULL DEFAULT true`)
- `blackout_windows` (`jsonb NOT NULL DEFAULT '[]'::jsonb`, contoh: `[{"tz": "UTC", "start": "21:00", "end": "22:15", "reason": "Daily Rollover"}]`)
- `auto_close_before_swap` (`boolean NOT NULL DEFAULT false`, opsi tutup posisi otomatis sebelum jam swap broker untuk aset berswap seperti BTCUSD)
- `swap_close_utc_hhmm` (`text NOT NULL DEFAULT '23:45'`, jam UTC batas tutup sebelum rollover swap)
- `updated_at` (`timestamptz NOT NULL DEFAULT now()`)
- **Unique Constraint:** `UNIQUE (account_id, canonical_symbol)`

### 2.7 `bot_heartbeats` & View `v_bot_heartbeat_status`
1 baris per akun (`UPSERT` tiap `15s` saat aktif / `30s` saat idle), sekaligus berfungsi sebagai **DB Instance Lease**.
- `account_id` (`uuid PK`, FK `trading_accounts(id) ON DELETE CASCADE`)
- `owner_id` (`uuid NOT NULL`, FK `auth.users(id)`)
- `instance_id` (`uuid NOT NULL`, ID proses worker aktif)
- `lease_expires_at` (`timestamptz NOT NULL`)
- `bot_state` (`text NOT NULL CHECK (bot_state IN ('BOOTING', 'PREFLIGHT_RECONCILE', 'RUNNING', 'PAUSED', 'CIRCUIT_BREAKER_TRIPPED', 'ERROR_RECONNECT'))`)
- `mt5_connected` (`boolean NOT NULL DEFAULT false`)
- `algo_trading_allowed` (`boolean NOT NULL DEFAULT false`, deteksi `10027` zombie)
- `balance` (`numeric(14,2) NOT NULL DEFAULT 0`)
- `equity` (`numeric(14,2) NOT NULL DEFAULT 0`)
- `free_margin` (`numeric(14,2) NOT NULL DEFAULT 0`)
- `margin_level_pct` (`numeric(8,2) NULL`)
- `floating_pnl` (`numeric(14,2) NOT NULL DEFAULT 0`, sudah termasuk swap & estimasi komisi)
- `daily_pnl` (`numeric(14,2) NOT NULL DEFAULT 0`)
- `daily_dd_used_pct` (`numeric(6,2) NOT NULL DEFAULT 0`)
- `overall_dd_used_pct` (`numeric(6,2) NOT NULL DEFAULT 0`)
- `open_positions_count` (`integer NOT NULL DEFAULT 0`)
- `live_spreads` (`jsonb NOT NULL DEFAULT '{}'::jsonb`)
- `last_eval_summary` (`jsonb NOT NULL DEFAULT '[]'::jsonb`, **Decision Radar**: ringkasan 5-10 evaluasi sinyal terakhir, misal alasan `SKIP` / `HOLD` / `APPROVED`)
- `cpu_mem_mb` (`numeric(8,2) NULL`)
- `engine_version` (`text NULL`)
- `last_seen_at` (`timestamptz NOT NULL DEFAULT now()`)

**View `v_bot_heartbeat_status` (`security_invoker = true`):**
Menghitung `staleness_seconds = GREATEST(0, EXTRACT(EPOCH FROM (now() - last_seen_at))::int)` dan `connection_status` (`ONLINE` <= 35s, `DEGRADED` 36-75s, `OFFLINE` > 75s) di sisi server agar kebal *clock skew* HP/browser.

### 2.8 `bot_commands`
Antrean perintah jarak jauh dengan *idempotency*, TTL, atomic claiming, dan dukungan `PARTIAL_FAILED`.
- `id` (`uuid PK DEFAULT gen_random_uuid()`)
- `account_id` (`uuid NOT NULL`, FK `trading_accounts(id) ON DELETE CASCADE`)
- `owner_id` (`uuid NOT NULL`, FK `auth.users(id)`)
- `idempotency_key` (`uuid NOT NULL UNIQUE`)
- `command_type` (`text NOT NULL CHECK (command_type IN ('START', 'PAUSE', 'PANIC_CLOSE_BOT', 'PANIC_CLOSE_ALL', 'CLOSE_TICKET', 'RELOAD_CONFIG', 'RESET_CB', 'SYNC_NOW'))`)
- `payload` (`jsonb NOT NULL DEFAULT '{}'::jsonb`)
- `status` (`text NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'ACK', 'EXECUTED', 'PARTIAL_FAILED', 'FAILED', 'EXPIRED'))`)
- `claimed_by` (`uuid NULL`, `instance_id` bot yang mengeklaim secara atomik)
- `result_message` (`text NULL`)
- `result_payload` (`jsonb NOT NULL DEFAULT '{}'::jsonb`, contoh: `{"closed": [101], "failed": [{"position_id": 102, "retcode": 10018}]}`)
- `expires_at` (`timestamptz NOT NULL`)
- `acked_at` (`timestamptz NULL`)
- `executed_at` (`timestamptz NULL`)
- `created_at` (`timestamptz NOT NULL DEFAULT now()`)

### 2.9 `trades` (Read-Only bagi Frontend)
Menggunakan `mt5_position_id` (bukan `mt5_ticket` yang ambigu) dan menyimpan agregasi `OUT deals` agar akurat saat terjadi *partial fill* / *partial close*.
- `id` (`uuid PK DEFAULT gen_random_uuid()`)
- `account_id` (`uuid NOT NULL`, FK `trading_accounts(id) ON DELETE CASCADE`)
- `owner_id` (`uuid NOT NULL`, FK `auth.users(id)`)
- `mt5_position_id` (`bigint NOT NULL`)
- `entry_deal_ticket` (`bigint NULL`)
- `magic_number` (`integer NOT NULL`)
- `canonical_symbol` (`text NOT NULL`)
- `broker_symbol` (`text NOT NULL`)
- `side` (`text NOT NULL CHECK (side IN ('BUY', 'SELL'))`)
- `requested_volume` (`numeric(8,2) NOT NULL`)
- `filled_volume` (`numeric(8,2) NOT NULL`)
- `open_price` (`numeric(16,5) NOT NULL`)
- `stop_loss` (`numeric(16,5) NULL`)
- `take_profit` (`numeric(16,5) NULL`)
- `close_price` (`numeric(16,5) NULL`, *weighted average* jika ditutup parsial)
- `commission` (`numeric(12,2) NOT NULL DEFAULT 0`)
- `estimated_exit_commission` (`numeric(12,2) NOT NULL DEFAULT 0`)
- `swap` (`numeric(12,2) NOT NULL DEFAULT 0`)
- `net_profit` (`numeric(14,2) NOT NULL DEFAULT 0`)
- `risk_amount_usd` (`numeric(12,2) NULL`)
- `achieved_rr` (`numeric(6,2) NULL`)
- `status` (`text NOT NULL CHECK (status IN ('OPEN', 'CLOSED', 'CANCELLED'))`)
- `mt5_close_reason_code` (`smallint NULL`, kode asli `deal.reason` MT5)
- `close_reason` (`text NULL`, contoh: `'TP_HIT'`, `'SL_HIT'`, `'STOP_OUT'`, `'PANIC_CLOSE'`, `'MANUAL_MT5'`)
- `close_deals_json` (`jsonb NOT NULL DEFAULT '[]'::jsonb`, daftar seluruh `OUT deal_ticket`)
- `strategy_code` (`text NOT NULL`)
- `session_tag` (`text NULL`)
- `signal_metadata` (`jsonb NOT NULL DEFAULT '{}'::jsonb`)
- `opened_at` (`timestamptz NOT NULL`)
- `closed_at` (`timestamptz NULL`)
- **Unique Constraint:** `UNIQUE (account_id, mt5_position_id)`

### 2.10 `equity_snapshots`, `backtest_runs`, dan `alert_logs`
- **`equity_snapshots`:** `id` (`bigint IDENTITY PK`), `account_id`, `owner_id`, `balance`, `equity`, `daily_pnl`, `recorded_at` (`timestamptz DEFAULT now()`). Dicatat tiap `15 menit` atau segera saat posisi ditutup.
- **`backtest_runs`:** `id` (`uuid PK`), `owner_id`, `strategy_code`, `canonical_symbol`, `htf_timeframe`, `ltf_timeframe`, `start_date`, `end_date`, `total_trades`, `win_rate_pct`, `profit_factor`, `max_dd_pct`, `net_return_pct`, `params_snapshot` (`jsonb`), `notes`, `created_at`.
- **`alert_logs` (DDL Lengkap):**
  - `id` (`bigint GENERATED ALWAYS AS IDENTITY PK`)
  - `account_id` (`uuid NOT NULL`, FK `trading_accounts(id) ON DELETE CASCADE`)
  - `owner_id` (`uuid NOT NULL`, FK `auth.users(id)`)
  - `severity` (`text NOT NULL CHECK (severity IN ('INFO', 'WARN', 'CRITICAL'))`)
  - `category` (`text NOT NULL`, contoh: `'TRADE'`, `'CIRCUIT_BREAKER'`, `'COMMAND'`, `'MT5_CONN'`, `'ALGO_DISABLED'`)
  - `message` (`text NOT NULL`)
  - `dedup_key` (`text NULL`)
  - `sent_to_telegram` (`boolean NOT NULL DEFAULT false`)
  - `telegram_error` (`text NULL`)
  - `created_at` (`timestamptz NOT NULL DEFAULT now()`)

### 2.11 Modul Barakah Profit-Sharing Journal (50% Owner : 50% Dana Infaq)
Semua persentase dan pos penyaluran bersifat dinamis (*zero hardcoded master data*), dipisahkan otomatis per `account_id` (simulasi untuk `DEMO`, riil untuk `LIVE`/`PROP_FIRM`):

- **`profit_sharing_configs`** (1-to-1 per `trading_account`):
  - `account_id` (`uuid PK`, FK `trading_accounts(id) ON DELETE CASCADE`)
  - `owner_id` (`uuid NOT NULL`, FK `auth.users(id)`)
  - `is_enabled` (`boolean NOT NULL DEFAULT true`)
  - `owner_share_pct` (`numeric(5,2) NOT NULL DEFAULT 50.00 CHECK (owner_share_pct >= 0 AND owner_share_pct <= 100)`)
  - `charity_share_pct` (`numeric(5,2) NOT NULL DEFAULT 50.00 CHECK (charity_share_pct >= 0 AND charity_share_pct <= 100 AND owner_share_pct + charity_share_pct = 100)`)
  - `settlement_cadence` (`text NOT NULL DEFAULT 'WEEKLY' CHECK (settlement_cadence IN ('WEEKLY', 'MONTHLY', 'ON_WITHDRAWAL'))`)
  - `profit_sharing_hwm` (`numeric(14,2) NOT NULL DEFAULT 0`, kumulatif net realized profit tertinggi yang sudah dibagi hasil)
  - `swap_free_warning_enabled` (`boolean NOT NULL DEFAULT true`, memicu warning jika ada trade dengan `swap != 0`)
  - `updated_at` (`timestamptz NOT NULL DEFAULT now()`)
- **`charity_buckets`** (Pos penyaluran dinamis per owner/akun, total `allocation_pct = 100` dari porsi 50% Infaq):
  - `id` (`uuid PK DEFAULT gen_random_uuid()`)
  - `owner_id` (`uuid NOT NULL`, FK `auth.users(id)`)
  - `code` (`text NOT NULL`, contoh: `'PARENTS_KIN'`, `'POOR_WIDOWS'`, `'ORPHANS_EDU'`, `'JARIYAH_WAQF'`, `'EMERGENCY_TRAVELER'`)
  - `name` (`text NOT NULL`)
  - `allocation_pct` (`numeric(5,2) NOT NULL CHECK (allocation_pct > 0 AND allocation_pct <= 100)`)
  - `priority_order` (`smallint NOT NULL`)
  - `dalil_reference` (`text NOT NULL`, contoh: `'QS. Al-Baqarah: 215; HR. Bukhari 1427 & 1461'`)
  - `description` (`text NOT NULL`)
  - `is_active` (`boolean NOT NULL DEFAULT true`)
  - **Unique Constraint:** `UNIQUE (owner_id, code)`
- **`profit_sharing_ledgers`** (Rekap periode bagi hasil berbasis HWM Net Realized Profit):
  - `id` (`uuid PK DEFAULT gen_random_uuid()`)
  - `account_id` (`uuid NOT NULL`, FK `trading_accounts(id) ON DELETE CASCADE`)
  - `owner_id` (`uuid NOT NULL`, FK `auth.users(id)`)
  - `period_start` (`date NOT NULL`)
  - `period_end` (`date NOT NULL`)
  - `period_net_profit` (`numeric(14,2) NOT NULL`, bisa negatif saat *drawdown*)
  - `cumulative_net_profit` (`numeric(14,2) NOT NULL`)
  - `hwm_before` (`numeric(14,2) NOT NULL`)
  - `hwm_after` (`numeric(14,2) NOT NULL`)
  - `allocatable_profit` (`numeric(14,2) NOT NULL CHECK (allocatable_profit >= 0)`)
  - `owner_share_amount` (`numeric(14,2) NOT NULL CHECK (owner_share_amount >= 0)`)
  - `charity_share_amount` (`numeric(14,2) NOT NULL CHECK (charity_share_amount >= 0)`)
  - `bucket_breakdown_json` (`jsonb NOT NULL DEFAULT '[]'::jsonb`, snapshot pembagian ke 5 pos saat periode dikunci)
  - `currency` (`text NOT NULL DEFAULT 'USD'`)
  - `status` (`text NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN', 'LOCKED', 'FULLY_DISBURSED'))`)
  - `created_at` (`timestamptz NOT NULL DEFAULT now()`)
- **`charity_disbursements`** (Catatan penyaluran aktual dari dana infaq ke penerima/lembaga):
  - `id` (`uuid PK DEFAULT gen_random_uuid()`)
  - `owner_id` (`uuid NOT NULL`, FK `auth.users(id)`)
  - `account_id` (`uuid NOT NULL`, FK `trading_accounts(id) ON DELETE CASCADE`)
  - `ledger_id` (`uuid NULL`, FK `profit_sharing_ledgers(id) ON DELETE SET NULL`)
  - `bucket_id` (`uuid NOT NULL`, FK `charity_buckets(id)`)
  - `amount` (`numeric(14,2) NOT NULL CHECK (amount > 0)`)
  - `currency` (`text NOT NULL DEFAULT 'USD'`)
  - `recipient_name` (`text NOT NULL`, boleh anonim/inisial demi adab menjaga kehormatan penerima)
  - `channel` (`text NULL`, contoh: `'CASH'`, `'BANK_TRANSFER'`, `'LAZ_RESMI'`)
  - `notes` (`text NULL`)
  - `disbursed_at` (`timestamptz NOT NULL DEFAULT now()`)

---

## 3. PostgreSQL RPC & Strategi Index

### 3.1 Fungsi RPC Wajib (Migrasi Fase 2)
1. **`claim_pending_commands(p_account_id uuid, p_instance_id uuid)` (`service_role` only):**
   - Langkah 1: `UPDATE bot_commands SET status = 'EXPIRED', result_message = 'TTL exceeded' WHERE account_id = p_account_id AND status = 'PENDING' AND expires_at < now();`
   - Langkah 2: `UPDATE bot_commands SET status = 'ACK', claimed_by = p_instance_id, acked_at = now() WHERE id IN (SELECT id FROM bot_commands WHERE account_id = p_account_id AND status = 'PENDING' AND expires_at >= now() ORDER BY created_at ASC FOR UPDATE SKIP LOCKED) RETURNING *;`
2. **`get_server_time()` (`authenticated`):** Mengembalikan `now()` UTC untuk sinkronisasi *clock offset* client.
3. **`get_equity_curve(p_account_id uuid, p_range text)` (`authenticated`, `security_invoker = true`):** Downsampling server-side via `date_bin` (`15m` untuk `7D`, `1h` untuk `30D`, `1d` untuk `ALL`) agar UI tidak menarik puluhan ribu baris.

### 3.2 Index Performa
```sql
CREATE INDEX idx_bot_commands_pending
  ON bot_commands (account_id, created_at ASC)
  WHERE status = 'PENDING';

CREATE INDEX idx_trades_account_status_opened
  ON trades (account_id, status, opened_at DESC);

CREATE INDEX idx_equity_snapshots_account_time
  ON equity_snapshots (account_id, recorded_at DESC);

CREATE INDEX idx_alert_logs_account_time
  ON alert_logs (account_id, created_at DESC);
```

---

## 4. Hardening Row Level Security (RLS) & Realtime

Seluruh tabel wajib mengaktifkan `ENABLE ROW LEVEL SECURITY`. Semua policy tabel anak memverifikasi `owner_id = auth.uid()` **DAN** kepemilikan `EXISTS (SELECT 1 FROM trading_accounts ta WHERE ta.id = account_id AND ta.owner_id = auth.uid())`:

| Tabel | Akses Frontend (`authenticated` + JWT) | Akses Bot (`service_role`) |
| :--- | :--- | :--- |
| `user_preferences`, `trading_accounts`, `symbol_session_rules`, `backtest_runs`, `profit_sharing_configs`, `charity_buckets`, `profit_sharing_ledgers`, `charity_disbursements` | `SELECT`, `INSERT`, `UPDATE`, `DELETE` (milik `auth.uid()`) | Full |
| `bot_configs` | `SELECT`, `UPDATE` (milik `auth.uid()`; **trigger `BEFORE UPDATE` memblokir client mengubah `circuit_breaker_tripped` & `circuit_breaker_reason`**) | Full |
| `bot_commands` | `SELECT` & `INSERT` saja (**`WITH CHECK (status = 'PENDING' AND expires_at <= now() + interval '5 minutes')`**); **NO `UPDATE`, NO `DELETE`** | Full (via atomic RPC) |
| `trades`, `bot_heartbeats`, `account_runtime_state`, `equity_snapshots`, `alert_logs` | **`SELECT` only (Read-Only)** | Full |
| `strategy_catalog` | **`SELECT` only** | Full |

**Publikasi Supabase Realtime:** Hanya pada 4 tabel: `bot_heartbeats`, `bot_commands`, `trades`, dan `bot_configs`.

---

## 5. Proyeksi Kuota Supabase Free Tier (Storage, Realtime & Egress)

### 5.1 Storage (Batas Free Tier: 500 MB)
- Proyeksi 2 akun aktif selama 1 tahun (`bot_heartbeats` 2 baris in-place, `equity_snapshots` ~70k baris, `trades` ~3.6k baris, `bot_commands` ~3.6k baris, `alert_logs` ~7.3k baris): **~35 - 50 MB (< 10% kuota 500 MB)**.
- Retensi opsional: prune `alert_logs` & `bot_commands` selesai `> 90 hari`; downsample `equity_snapshots > 180 hari` menjadi 1 titik/hari.

### 5.2 Realtime Messages & Egress (Batas Free Tier: 2.000.000 Pesan/bln & 5 GB Egress/bln)
- **Heartbeat 15 detik (aktif ~12 jam/hari) + 30 detik (idle ~12 jam/hari):** `~4.320` writes/hari/akun (`~130k/bln` per akun).
- **Fan-out dengan 1-2 client aktif bersamaan** (filter khusus 1 `account_id` aktif + pause saat tab/app di-background): estimasi **~200.000 - 450.000 Realtime messages/bulan (< 25% dari batas 2 Juta/bulan)**.
- **Egress:** Payload JSON kecil + RPC downsampling grafik -> estimasi **< 0.5 GB/bulan (< 10% dari batas 5 GB/bulan)**.
