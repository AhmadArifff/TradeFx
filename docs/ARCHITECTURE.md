# System Architecture Plan: TradeFX

- **Versi:** 1.1.0 (Production-Hardened Spec)
- **Tanggal:** 2026-12-24
- **Dokumen Terkait:**
  - [PRD.md](./PRD.md)
  - [DATABASE_SCHEMA.md](./DATABASE_SCHEMA.md)

---

## 1. Arsitektur Tingkat Tinggi (Outbound Command Bus & 1-Process-Per-Terminal)

TradeFX menggunakan pola **Outbound-Only Supabase Command Bus** (0 port terbuka di PC/VPS trading) dipadukan dengan isolasi **1 OS Process Bot = 1 Instalasi MT5 Portable (`/portable`) = 1 `account_id`**.

> **Alasan Isolasi Proses MT5:** Paket resmi `MetaTrader5` Python menggunakan *global IPC state per OS process* yang hanya dapat terhubung ke 1 terminal MT5 dalam 1 waktu. Menjalankan 2 akun di 1 proses dengan memanggil `mt5.login()` bergantian akan memutus stream data dan berisiko mengeksekusi order/`PANIC_CLOSE` ke akun yang salah. Multi-account pada 1 PC/VPS dijalankan sebagai proses worker terpisah dengan direktori MT5 `/portable`, `.env`, dan local lockfile masing-masing.

```mermaid
flowchart LR
    subgraph Clients["Frontend Clients (Public Internet)"]
        WEB["Web Dashboard\nNuxt 3 SPA + Tailwind\n(Cloudflare Pages / Vercel)"]
        MOB["Mobile App\nFlutter Android\n(APK / GitHub Actions)"]
    end

    subgraph Cloud["Cloud Control Plane (Zero-Cost Tier)"]
        AUTH["Supabase Auth\n(JWT + Strict Owner RLS)"]
        DB[("Supabase PostgreSQL\n+ Realtime + Atomic RPC\n(500 MB / 2M Msg Free Tier)")]
        TG["Telegram Bot API\n(1-Way Async Priority Queue)"]
    end

    subgraph TradingHost["Trading Host (PC Lokal / Broker Free VPS Windows)"]
        subgraph Worker1["Isolated Worker #1 (Account A)"]
            BOT1["Python Bot Process #1\n- Local Mutex + DB Lease\n- Preflight & Reconcile\n- 8-Gate RiskManager\n- DSTSessionFilter (True UTC)\n- BaseStrategy (SnR v1)"]
            MT5_1["MT5 Terminal #1\n(/portable, Hedging)"]
        end
        LOCAL[("Local OHLCV Store\n(.parquet True UTC)")]
    end

    WEB -->|"HTTPS + JWT"| AUTH
    MOB -->|"HTTPS + JWT"| AUTH
    WEB <-->|"RLS Queries + Filtered Realtime"| DB
    MOB <-->|"RLS Queries + Filtered Realtime"| DB

    BOT1 <-->|"Outbound HTTPS + WS\n(Service Role Key)"| DB
    BOT1 -->|"Outbound HTTPS (Rate-Limited)"| TG
    BOT1 <-->|"Local Disk I/O"| LOCAL
    BOT1 <-->|"Native Windows IPC"| MT5_1
```

---

## 2. Struktur Monorepo (Lightweight Polyglot)

```text
TradeFX/
├── docs/
│   ├── PRD.md                     # Spesifikasi produk, 8-gate risk, 3 tema, roadmap
│   ├── ARCHITECTURE.md            # Arsitektur teknis, preflight, retcode map, fault recovery
│   └── DATABASE_SCHEMA.md         # ERD, DDL PostgreSQL, Atomic RPC, RLS, kuota Free Tier
├── supabase/
│   ├── migrations/                # SQL migrations berurutan (SSOT skema DB & RPC)
│   └── seed.sql                   # Data awal strategy_catalog (SNR_MULTI_TF_V1)
├── packages/
│   └── design-tokens/             # JSON token 3 tema (Pixel, Dark, Fintech) SSOT Nuxt & Flutter
│       └── themes.json
├── apps/
│   ├── bot-engine/                # Python 3.11/3.12 (Windows Native MT5)
│   │   ├── src/
│   │   │   ├── core/              # config_schema (Pydantic v2), state_machine, lockfile, ntp_check
│   │   │   ├── mt5/               # connector, symbol_normalizer, order_executor, retcode_handler
│   │   │   ├── risk/              # risk_manager (8 gates), position_sizer, circuit_breaker, dd_recovery
│   │   │   ├── sessions/          # utc_normalizer, dst_session_filter (zoneinfo + tzdata)
│   │   │   ├── strategies/        # base_strategy, snr_multi_tf (+ future snd, smc)
│   │   │   ├── backtest/          # parquet_store, event_backtester, metrics_reporter
│   │   │   ├── sync/              # supabase_client, command_bus, heartbeat_worker, reconciler
│   │   │   └── notify/            # telegram_async_queue
│   │   ├── tests/                 # pytest unit & integration tests (mock MT5 & look-ahead tests)
│   │   ├── data/                  # lokal OHLCV .parquet & local failover state (di-gitignore)
│   │   ├── pyproject.toml
│   │   └── .env.example
│   ├── web-nuxt/                  # Nuxt 3 SPA + Tailwind + Pinia + Vue Query (Prioritas #1)
│   └── mobile-flutter/            # Flutter 3.x Android + ThemeExtension (Prioritas #2)
└── .gitignore
```

---

## 3. Strategi Zero-Cost Hosting & Batasan Nyata

| Layer | Solusi Rp 0 (Fase 1-4) | Batasan Nyata & Mitigasi |
| :--- | :--- | :--- |
| **MT5 + Python Bot Engine** | **Fase 1-4 (Dev & Forward Test):** PC/Laptop Windows lokal.<br>**Live 24/7:** **VPS Windows Gratis dari Broker** (2-4 GB RAM) atau mini-PC/laptop bekas di rumah. | AWS EC2 Free Tier (`t2/t3.micro`, 1 GB RAM) terlalu sesak untuk Windows + MT5 + Python (rawan *freeze* saat news XAUUSD) -> **tidak direkomendasikan**. Gunakan 1 folder MT5 `/portable` per akun jika menjalankan > 1 akun di 1 mesin. |
| **Database & Realtime** | **Supabase Free Tier** (500 MB DB, 2M Realtime msg/bln, 5 GB egress/bln). | 1) **Storage:** 0 raw OHLCV di Supabase (pakai `.parquet` lokal).<br>2) **Realtime 2M Cap:** Heartbeat di-set **15 detik** (`30 detik` saat `PAUSED`), client hanya subscribe `account_id` aktif & *pause* saat tab/app di-background.<br>3) **Auto-Pause 7 Hari:** Jika bot dimatikan > 7 hari saat dev/liburan, unpause manual di dashboard Supabase atau gunakan scheduled keep-alive ringan. |
| **Web Dashboard** | **Cloudflare Pages** (atau Vercel Hobby). | Gratis *unlimited bandwidth* (Cloudflare Pages), static SPA build (`ssr: false`). |
| **Mobile App** | Build APK lokal atau **GitHub Actions** (2.000 menit/bln gratis). | Distribusi APK pribadi tanpa biaya Google Play Console ($25). |
| **Notifikasi** | **Telegram Bot API** (1-way outbound). | Rate limit (1 msg/s chat, 20 msg/m grup) dimitigasi dengan *async priority queue* & *dedup cooldown*. |

---

## 4. Desain Modular Python Bot Engine (`apps/bot-engine`)

### 4.1 Komponen Inti & Batas Tanggung Jawab
1. **`LocalLock` & `InstanceLease` (Anti Split-Brain):**
   - Saat startup, bot mengunci Windows Named Mutex / lockfile `data/lock_<account_id>.lock` secara eksklusif.
   - Bot membuat `instance_id` (UUID per proses) dan mengklaim lease di `bot_heartbeats` (`lease_expires_at = now + 45s`). Jika ada `instance_id` lain yang lease-nya masih aktif, proses baru **langsung menolak masuk `RUNNING`** dan mengirim alert `CRITICAL`.
2. **`MT5Connector` & `SymbolNormalizer`:**
   - **Preflight Verification:** Memastikan `mt5.account_info().login == trading_accounts.mt5_login`, `server == mt5_server`, `margin_mode == ACCOUNT_MARGIN_MODE_RETAIL_HEDGING` (tolak Netting di MVP), serta memeriksa `terminal_info().trade_allowed` dan `account_info().trade_expert` (dilaporkan sebagai `algo_trading_allowed` di heartbeat).
   - **Dynamic Filling Mode:** Membaca bitmask `symbol_info.filling_mode`:
     - Jika `filling_mode & 2`: `ORDER_FILLING_IOC`
     - Else jika `filling_mode & 1`: `ORDER_FILLING_FOK`
     - Else: `ORDER_FILLING_RETURN`
   - **Stops & Freeze Level:** Memvalidasi SL/TP terhadap `trade_stops_level` saat entry, serta memeriksa `trade_freeze_level` sebelum modify/close.
   - **True UTC Normalization:** Timestamp candle MT5 (`copy_rates_*`) menggunakan *Broker Server Time* (misal UTC+2/UTC+3). `UTCNormalizer` menghitung offset server ke UTC (`round((tick.time - time.time()) / 900) * 900` dengan fallback `broker_server_tz`) dan menormalisasi **seluruh** candle ke **True UTC** sebelum masuk `.parquet`, `DSTSessionFilter`, maupun `BaseStrategy`. Pengecekan *clock drift* OS dilakukan terhadap **NTP** (bukan terhadap jam server broker!).
3. **`BaseStrategy` & `SnRMultiTFStrategy`:**
   - Bersifat murni (*pure/stateless*): menerima dataframe HTF & LTF yang sudah *closed* dalam True UTC + `params` (divalidasi **Pydantic v2**), menghasilkan `TradeSignal`.
   - Menerapkan aturan *anti-repainting* (swing fractal baru terlihat saat `ltf_close_time >= htf_confirm_bar_close_time`), *zone invalidation*, *zero-range candle guard*, `max_trades_per_zone`, dan `cooldown_bars_after_sl`.
4. **`RiskManager` (8 Gerbang + True Accounting + Midnight Recovery):**
   - Menggunakan `mt5.order_calc_profit()` untuk perhitungan risiko akurat terhadap `account_currency` + estimasi komisi *round-trip*.
   - Menggunakan `mt5.order_calc_margin()` untuk **Gerbang #8 (`Margin Guard`)**.
   - Menghitung True Equity / True Daily PnL mencakup `profit + swap + entry_commission + estimated_exit_commission`.
   - Menjalankan **2-Tier Circuit Breaker** berbasis `daily_dd_basis` (`EQUITY | BALANCE | MAX_BALANCE_EQUITY`).
   - **Midnight Downtime Recovery:** Menyimpan `daily_reset_date` di lokal failover & `account_runtime_state`. Jika bot baru menyala setelah melewati jam 00:00 `daily_reset_tz`, bot merekonstruksi `daily_start_balance = current_balance - sum(net_pnl deals sejak 00:00 via history_deals_get)` agar kerugian sejak tengah malam tidak terhapus.
5. **Custom Event-Driven Pandas Backtester (Pengganti `Backtesting.py` untuk Parity Penuh):**
   - Menggunakan data `.parquet` True UTC (termasuk kolom `spread` historis MT5), memanggil langsung `SnRMultiTFStrategy` dan `RiskManager` yang sama persis dengan live engine.
   - Memodelkan eksekusi Bid/Ask (BUY entry ASK/SL BID; SELL entry BID/SL ASK), komisi *round-trip*, *slippage*, dan mendukung penuh *fractional lot* pada instrumen harga tinggi seperti `BTCUSD` ($90,000+) tanpa distorsi *price scaling*.
6. **Pemetaan Retcode MT5 (`retcode_handler.py`):**

| Retcode MT5 | Arti | Penanganan Standar Bot |
| :--- | :--- | :--- |
| `10009` (`DONE`) | Sukses penuh | Catat `position_id` & `entry_deal_ticket` ke `trades`, kirim Telegram `INFO`. |
| `10010` (`DONE_PARTIAL`) | Terisi sebagian | Gunakan `result.volume` aktual (bukan volume request), log `WARN` + sinkron `trades`. |
| `10004` (`REQUOTE`), `10021` (`PRICE_OFF`), `10029` (`FROZEN`) | Transien / harga bergerak | Untuk entry: cek ulang spread & max retry 2x (jika masih gagal -> skip). Untuk `PANIC_CLOSE`: retry 3x dengan jeda `500ms`, lalu laporkan `PARTIAL_FAILED` bila tetap gagal. |
| `10018` (`MARKET_CLOSED`) | Pasar tutup (misal Gold weekend) | Tolak entry (log `INFO`); untuk `PANIC_CLOSE`: jangan loop tanpa henti, tandai tiket gagal & kembalikan status `PARTIAL_FAILED`. |
| `10019` (`NO_MONEY`) | Margin tidak cukup | Log `CRITICAL`, kirim alert Telegram, evaluasi ulang `max_margin_usage_pct`. |
| `10027` (`CLIENT_DISABLES_AT`) | Tombol Algo Trading di MT5 mati | Jangan spam retry! Set `algo_trading_allowed = false` di heartbeat, kirim alert Telegram `CRITICAL` (dedup 15 menit). |
| `10030` (`INVALID_FILL`) | Mode filling ditolak broker | Log `CRITICAL`, re-query `symbol_info.filling_mode`, alert Telegram. |

### 4.2 State Machine Bot Engine (Dengan `PREFLIGHT_RECONCILE`)

```mermaid
stateDiagram-v2
    [*] --> BOOTING
    BOOTING --> PREFLIGHT_RECONCILE : "Local Mutex OK & MT5 IPC Init OK"
    BOOTING --> ERROR_RECONNECT : "MT5 IPC Failed"

    PREFLIGHT_RECONCILE --> ERROR_RECONNECT : "Account Mismatch / Netting Mode / Lease Conflict"
    PREFLIGHT_RECONCILE --> CIRCUIT_BREAKER_TRIPPED : "Reconciled DD >= Hard Limit"
    PREFLIGHT_RECONCILE --> PAUSED : "safe_boot_paused = true OR DB is_running = false"
    PREFLIGHT_RECONCILE --> RUNNING : "All Checks Pass & is_running = true"

    RUNNING --> PAUSED : "Cmd PAUSE / Soft Pause / Algo Disabled"
    RUNNING --> CIRCUIT_BREAKER_TRIPPED : "Daily Hard DD OR Overall DD Tripped"
    RUNNING --> ERROR_RECONNECT : "MT5 IPC Lost"

    PAUSED --> RUNNING : "Cmd START & CB Clear & Algo Allowed"
    PAUSED --> ERROR_RECONNECT : "MT5 IPC Lost"

    CIRCUIT_BREAKER_TRIPPED --> PAUSED : "New Day Reset (Daily CB) OR Owner Cmd RESET_CB"

    ERROR_RECONNECT --> PREFLIGHT_RECONCILE : "Reconnect Success (Backoff)"
```

---

## 5. Protokol Command Bus, Heartbeat & Telegram Queue

### 5.1 Atomic Claim & Sequence `PANIC_CLOSE_ALL` (Mendukung `PARTIAL_FAILED`)

```mermaid
sequenceDiagram
    participant User as Owner (Web / Flutter)
    participant DB as Supabase PostgreSQL
    participant Bot as Python Bot Worker
    participant MT5 as MetaTrader 5
    participant TG as Telegram Async Queue

    User->>DB: INSERT bot_commands (PANIC_CLOSE_ALL, idempotency_key, expires_at=now+60s)
    DB-->>Bot: Realtime Push (or 5s Fallback Poll)
    Bot->>DB: RPC claim_pending_commands(account_id, instance_id)
    Note over DB: Atomically expires stale rows & claims valid PENDING via FOR UPDATE SKIP LOCKED
    DB-->>Bot: Claimed command (status=ACK)
    Bot->>MT5: Close positions (with dynamic filling_mode & 3x transient retry)
    MT5-->>Bot: Per-ticket results (closed list + failed list)
    alt All Positions Closed
        Bot->>DB: Sync trades + set is_running=false + command status=EXECUTED
        Bot->>TG: Enqueue CRITICAL "PANIC CLOSE selesai: semua posisi ditutup, bot PAUSED"
    else Some Positions Failed (e.g. 10018 Market Closed / 10029 Frozen)
        Bot->>DB: Sync closed trades + FORCE is_running=false + command status=PARTIAL_FAILED (result_payload)
        Bot->>TG: Enqueue CRITICAL "PANIC CLOSE PARTIAL_FAILED: X ditutup, Y gagal (cek MT5 segera!)"
    end
    DB-->>User: Realtime push update ke UI Web/Flutter
```

### 5.2 Heartbeat & Anti-Clock-Skew Staleness
- **Interval Heartbeat:** `15 detik` saat `RUNNING` (dan `30 detik` saat `PAUSED` atau di luar jam sesi).
- **Anti-Clock-Skew:** UI membaca `staleness_seconds` dari View PostgreSQL `v_bot_heartbeat_status` (dihitung di server: `EXTRACT(EPOCH FROM (now() - last_seen_at))`) dan menyimpan `serverClockOffsetMs` dari RPC `get_server_time()` saat bootstrap, sehingga jam HP yang meleset tidak pernah menipu indikator online/offline.
- **Threshold Seragam (Web & Flutter):**
  - Belum ada row `bot_heartbeats`: **`NEVER_CONNECTED`**
  - `<= 35 detik`: **`ONLINE`** (`HUNTING` / `RESTING`)
  - `36 - 75 detik`: **`DEGRADED`** (Kuning, koneksi lambat)
  - `> 75 detik`: **`OFFLINE / STALE`** (Merah / `KO`, peringatan aktif pada tombol kontrol)

### 5.3 Telegram Bot API Async Priority Queue
- Pengiriman HTTP ke Telegram dijalankan pada *background worker thread/task* terpisah agar tidak pernah memblokir eksekusi order MT5.
- Menerapkan *priority queue* (`CRITICAL` mendahului `WARN`/`INFO`), *token-bucket rate limiter* (`<= 1 msg/detik`, `<= 18 msg/menit`), dan *dedup cooldown* berdasarkan `dedup_key` (misal maks 1 alert `MT5_DISCONNECTED` per 5 menit, maks 1 alert `ALGO_DISABLED` per 15 menit).
- Di MVP, Telegram bersifat **strictly 1-way outbound** (bot tidak memproses command dari chat Telegram untuk mencegah permukaan serangan tambahan).

---

## 6. Arsitektur Frontend (Web Nuxt 3 -> Mobile Flutter)

1. **Web Dashboard (`apps/web-nuxt`, Prioritas #1):**
   - Nuxt 3 SPA (`ssr: false`) di Cloudflare Pages; state dipisah antara `@tanstack/vue-query` (server state) dan Pinia (`account`, `theme`, `clockOffset`).
   - **Hemat Kuota Realtime:** Hanya subscribe channel untuk `selected_account_id`, dan otomatis *unsubscribe/pause* saat `document.visibilityState === 'hidden'` lalu re-fetch saat tab aktif kembali.
   - **Equity Curve Downsampling:** Memanggil PostgreSQL RPC `get_equity_curve(account_id, range)` agar chart `ALL` hanya menarik `<= 365` titik data (tidak menarik puluhan ribu baris).
   - **Theme Engine:** Root `<html data-theme="pixel|dark|fintech">` berbasis `packages/design-tokens/themes.json` + CSS variables, dengan *stacked cards* responsif `< 640px`.
2. **Mobile App (`apps/mobile-flutter`, Prioritas #2):**
   - Menggunakan `supabase_flutter`, kontrak tabel & RPC yang 100% identik, `ThemeExtension<TradeFxThemeTokens>`, cache lokal (SharedPreferences/Hive) untuk tampilan offline terakhir + banner *Reconnecting*, serta mematikan stream Realtime pada `AppLifecycleState.paused` dan me-refresh saat `AppLifecycleState.resumed`.

---

## 7. Matriks Mitigasi Edge-Case & Fault Recovery

| Skenario Gangguan | Dampak Potensial | Mitigasi Arsitektur |
| :--- | :--- | :--- |
| **Dual Bot Instance (PC lokal + VPS aktif bersamaan)** | Double order & tabrakan command | Local Windows Mutex + DB Lease Lock (`instance_id`, `lease_expires_at`) + Atomic RPC `claim_pending_commands()`. |
| **Tombol Algo Trading di MT5 mati (`10027`)** | Bot tampak `ONLINE` tapi gagal entry diam-diam | Preflight & heartbeat terus melapor `algo_trading_allowed`; UI tampilkan banner merah + Telegram `CRITICAL`. |
| **Bot mati lampu / Windows Update reboot melintasi 00:00** | Salah akun saat auto-start, atau `daily_start_equity` ter-reset menghapus loss hari ini | State wajib `PREFLIGHT_RECONCILE`: cek `(mt5_login, mt5_server)`, rekonstruksi `daily_start_balance` via `history_deals_get`, hitung ulang DD, opsi `safe_boot_paused = true`. |
| **Internet putus saat posisi terbuka** | Bot tidak bisa memantau/komunikasi | Hard SL & TP sudah berada di server broker; saat online kembali, `reconciler` menyinkronkan posisi & `close_reason` dari `deal.reason` asli MT5 (`SL/TP/SO/CLIENT/MOBILE`). |
| **`PANIC_CLOSE_ALL` gagal sebagian (`10018` / `10029`)** | Trader mengira akun sudah flat padahal XAUUSD masih terbuka | Retry transien 3x, paksa `is_running = false`, tandai `PARTIAL_FAILED` lengkap dengan `result_payload`, kirim alert Telegram `CRITICAL`. |
| **Supabase Free Tier Auto-Pause (7 hari idle) / 2M Realtime Cap** | Dashboard error atau stream Realtime terputus | Heartbeat `15s/30s` + single-account filtered Realtime + background pause menjaga pesan `< 600k/bln`; saat bot sengaja dimatikan `> 7 hari`, dokumentasikan prosedur unpause/keep-alive. |
| **Clock Drift OS Bot vs Jam HP User** | Filter sesi meleset atau status online/offline menipu | Bot cek *clock drift* terhadap **NTP** (alert jika `> 5 detik`), normalisasi MT5 ke **True UTC**; UI hitung staleness dari waktu server PostgreSQL (`v_bot_heartbeat_status`). |
