# Product Requirements Document (PRD): TradeFX

- **Versi:** 1.2.0 (Production-Hardened + Barakah 50/50 Journal)
- **Tanggal:** 2026-12-26
- **Status:** Approved & Hardened (Siap Eksekusi Fase 1 di branch `dev`)
- **Tipe Produk:** Personal Automated Trading Ecosystem (Single-Owner, Multi-Account Ready, Hedging Mode)
- **Dokumen Terkait:**
  - [ARCHITECTURE.md](./ARCHITECTURE.md) (Monorepo, 1-Process-Per-Terminal MT5, Command Bus, Risk Engine, Frontend & Mobile)
  - [DATABASE_SCHEMA.md](./DATABASE_SCHEMA.md) (ERD, Tabel Dinamis, `account_runtime_state`, Barakah Journal Tables, Atomic RPC, RLS)
  - [SHARIA_GUIDE.md](./SHARIA_GUIDE.md) (Dalil Al-Qur'an & Hadits Shahih Terverifikasi, 3 Rambu Fikih, & 5 Pos Penyaluran)

---

## 1. Ringkasan Eksekutif & Pernyataan Masalah

### 1.1 Masalah yang Diselesaikan
Trader ritel dan peserta *prop-firm challenge* yang mentransaksikan **XAUUSD (Gold)** dan **BTCUSD (Crypto)** di MetaTrader 5 (MT5) sering menghadapi 4 masalah utama:
1. **Emosi & Inkonsistensi Eksekusi:** Telat *cut loss*, menggeser *Stop Loss* (SL), atau *overtrading* saat pasar volatil.
2. **Kesalahan Manajemen Sesi, DST & Waktu Server Broker:** Jam buka sesi London dan New York bergeser 1 jam saat *Daylight Saving Time* (DST), sementara timestamp candle MT5 memakai *Broker Server Time* (umumnya EET/EEST) bukan UTC, serta XAUUSD dan BTCUSD punya karakteristik jam pasar dan *spread rollover* yang bertolak belakang.
3. **Risiko Infrastruktur Mahal atau Tidak Aman:** Menyewa VPS dan SaaS monitoring bulanan membebani trader tahap awal, sementara mengekspos API lokal langsung ke internet menimbulkan celah keamanan fatal pada akun trading.
4. **Kelelahan Visual (*Chart Fatigue*):** Tampilan terminal trading tradisional terasa kaku dan memicu stres saat memantau performa harian dari desktop maupun HP.

### 1.2 Visi Produk
**TradeFX** adalah ekosistem robot trading *zero-cost* (biaya infrastruktur mendekati Rp 0) dalam bentuk monorepo lintas-platform (**Python Bot Engine + MT5**, **Web Dashboard Nuxt 3**, dan **Mobile App Flutter Android**) yang menggabungkan:
- **Disiplin Eksekusi Otomatis & Proteksi Modal (*Prop-Firm Friendly 8-Gate Risk Engine & 2-Tier Circuit Breaker*)**,
- **Arsitektur Komunikasi Aman tanpa Port Terbuka (*Outbound-Only Supabase Command Bus*)**,
- **Strategi Modular Berbasis Data Terukur** (dimulai dari **Multi-Timeframe SnR + DST-Aware Session Filter**, siap diperluas ke SnD & SMC),
- **Pengalaman Monitoring Multi-Tema** (**Pixel / Retro 8-Bit Fungsional**, **Pro Dark Terminal**, dan **Clean Modern Fintech**).

### 1.3 Lensa Nilai Produk & KPI Utama
- **Arketipe Nilai:** *Capital Protection & Execution Discipline Tool* (alat bantu trading pribadi & *prop-firm challenge* untuk 1-2 akun MT5 berjenis **Hedging**).
- **Money Path:** Nilai ekonomi hadir dari konsistensi eksekusi strategi, disiplin *Risk-to-Reward* (minimal `1:2` berbasis harga Bid/Ask aktual), dan pencegahan *blown account* melalui *2-Tier Circuit Breaker* harian & keseluruhan.
- **KPI Utama Produk:**
  1. **Max Daily Drawdown Terjaga:** 0 pelanggaran batas rugi harian (default `3.0%` dengan *Soft Pause* `2.2%` & *Hard Liquidate* `2.7%`).
  2. **Max Overall Drawdown Terjaga:** 0 pelanggaran batas *drawdown* total (default `8.0%`).
  3. **Konsistensi Backtest vs Forward Test:** Deviasi sinyal *entry* akibat *repainting* / *look-ahead bias* = `0%` (100% *closed-candle*, True UTC, Bid/Ask + historical spread + komisi + slippage).
  4. **Keamanan & Latensi Perintah Jarak Jauh:** Perintah `PAUSE` / `PANIC_CLOSE` dieksekusi dalam `<= 3-5 detik` saat bot `ONLINE (<= 35s)`, ditandai `DEGRADED (36-75s)`, dan diperingatkan/kedaluwarsa otomatis bila bot `OFFLINE (> 75s)` (berdasarkan waktu server PostgreSQL, kebal *clock skew* HP).
  5. **Efisiensi Biaya & Kuota Free Tier:** Biaya operasional Fase 1-4 = `Rp 0`; pemakaian Supabase terjaga `< 10%` storage (`< 50 MB / 500 MB`) dan `< 30%` kuota Realtime (`< 600k / 2M` pesan/bulan).

---

## 2. Persona Pengguna & Akses

| Persona | Profil & Tujuan | Pain Points | Hak Akses |
| :--- | :--- | :--- | :--- |
| **Owner Trader (Single-Owner)** | Trader aktif pada XAUUSD & BTCUSD (akun demo, akun pribadi, dan/atau 1-2 akun *prop-firm* bertipe **Hedging**). Ingin mengotomatiskan strategi terukur, memantau PnL & batas *drawdown* dari Web/HP, serta punya tombol darurat (*Panic Close*). | Takut *spread* melebar saat rollover Gold, lupa pergeseran DST, takut *double execution* atau bot *zombie* saat tombol Algo Trading mati, dan tidak ingin membayar VPS mahal sebelum strategi terbukti. | Full access via **Supabase Auth** (`owner_id = auth.uid()`). Seluruh tabel dilindungi RLS; tabel sensitif (`trades`, `bot_heartbeats`, `account_runtime_state`) bersifat *read-only* bagi client, dan `bot_commands` hanya boleh `INSERT PENDING` (dilarang `UPDATE/DELETE`). |

---

## 3. Batasan Scope: Core Flow (MVP) vs Opsional Pelengkap

### 3.1 `[CORE FLOW - MVP]` (Wajib Ada di Rilis v1.0)
1. **Python Bot Engine (`apps/bot-engine`)**:
   - **Isolasi 1-Process-Per-Terminal:** 1 OS Process Python = 1 Terminal MT5 Portable (`/portable`) = 1 `account_id`, dilindungi local Windows Mutex/lockfile + DB instance lease agar mustahil terjadi *split-brain* / *double order*.
   - **Preflight & Dynamic Broker Normalization:** Wajib memverifikasi akun bertipe **Hedging** (`RETAIL_HEDGING`, akun Netting ditolak di MVP), kecocokan `(mt5_login, mt5_server)`, status `Algo Trading` aktif (`trade_allowed` & `trade_expert`), negosiasi `filling_mode` (`IOC`/`FOK`/`RETURN`), `trade_stops_level`, `trade_freeze_level`, serta normalisasi timestamp server broker ke **True UTC**.
   - **Hard Risk Manager (8 Gerbang, Prop-Firm Friendly):** Hitung ukuran lot via `mt5.order_calc_profit()` + estimasi komisi *round-trip*, cek *Free Margin & Margin Level* (`mt5.order_calc_margin()`), *Max Daily Loss* dengan `daily_dd_basis` dinamis (`EQUITY | BALANCE | MAX_BALANCE_EQUITY`) & **2-Tier Circuit Breaker**, *Max Overall DD*, *Max Open Positions*, dan *Max Spread Filter*.
   - **DST-Aware Session Filter (`zoneinfo` + `tzdata`):** Acuan `Asia/Tokyo`, `Europe/London`, `America/New_York` (berbasis True UTC) dengan toggle independen per aset (XAUUSD vs BTCUSD) & jendela *blackout rollover*.
   - **Arsitektur Strategi Modular (`BaseStrategy`) + Strategi MVP `SnRMultiTFStrategy`:** Deteksi zona SnR di H1/H4 + konfirmasi entry M15 (*closed candle*, anti-repaint, Bid/Ask aware, RR `>= 1:2`, anti *re-entry loop* via cooldown & zona invalidation).
   - **Custom Event-Driven Pandas Backtester:** Berjalan lokal menggunakan data `.parquet` True UTC, memanggil class `SnRMultiTFStrategy` & `RiskManager` yang **sama persis** dengan live engine, memodelkan *historical spread*, komisi, *slippage*, dan aman untuk instrumen harga tinggi seperti BTCUSD (`$90,000+`) tanpa limitasi *fractional lot* `Backtesting.py`. Ringkasan metrik diunggah ke `backtest_runs`.
   - **Supabase Command Bus Worker & Heartbeat:** Heartbeat tiap `15 detik` (`30 detik` saat `PAUSED`/di luar sesi), mendengarkan `bot_commands` via **Realtime WebSocket + 5 detik fallback poll** menggunakan RPC atomik `claim_pending_commands()`, dan *equity snapshot* tiap `15 menit`.
   - **Telegram Bot API (Strictly 1-Way Outbound, Async Queue):** Notifikasi *Trade Opened/Closed*, *2-Tier Circuit Breaker*, *Algo Trading Disabled (`10027`)*, *Command Executed/Partial Failed/Expired*, dan *Bot/MT5 Disconnected* dengan *rate limiter* & *dedup cooldown*.
2. **Web Dashboard (`apps/web-nuxt`) - Prioritas Frontend #1**:
   - Halaman Login (Supabase Auth) + Account Switcher (mendukung 1-2+ akun MT5) + indikator status server-side (`NEVER_CONNECTED`, `ONLINE`, `DEGRADED`, `OFFLINE`) dan peringatan `ALGO_TRADING_DISABLED`.
   - Dashboard Monitoring Utama: Equity, Balance, Daily PnL (termasuk swap & komisi), **Daily Drawdown Budget Progress Bar + Countdown Reset Server vs WIB**, Overall DD, Active Positions (`mt5_position_id`), Win Rate, dan Grafik *Equity Curve* (`7D / 30D / ALL` via RPC downsampling).
   - Panel Kontrol Jarak Jauh: `START`, `PAUSE`, `SYNC NOW`, `RESET_CB` (konfirmasi eksplisit), `PANIC CLOSE BOT` (khusus `magic_number` bot), dan `PANIC CLOSE ALL` (konfirmasi 2 langkah, menampilkan hasil akurat termasuk `PARTIAL_FAILED`).
   - Halaman Konfigurasi Dinamis: Edit *Risk %*, *2-Tier Daily DD*, *Overall DD*, *Margin Guard*, *Max Spread*, *Max Deviation*, *Timeframe*, dan *Session Toggle* per simbol.
   - Halaman Trade Journal (dengan `display_timezone` eksplisit WIB/UTC), **Barakah Profit-Sharing Journal (50% Owner : 50% Infaq berbasis HWM Net Profit + 5 Pos Penyaluran + Kartu Dalil & Rambu Fikih)**, & Backtest History.
   - **3 Tema UI Penuh (Responsif >= 360px):** **Pixel / Retro 8-Bit (Fungsional Ringan)**, **Pro Dark Terminal**, dan **Clean Modern Fintech**.
3. **Mobile App Android (`apps/mobile-flutter`) - Prioritas Frontend #2 (Setelah Web Nuxt Stabil)**:
   - Paritas fitur monitoring, kontrol bot, konfigurasi ringkas, *offline cache + auto-refresh saat resume*, pause Realtime saat app di-background, dan implementasi 3 Tema UI yang identik melalui `ThemeExtension`.

### 3.2 `[DI LUAR CORE FLOW / OPSIONAL FASE LANJUT]` (Post-MVP)
- Strategi lanjutan **`SnDStrategy`** (*Supply & Demand*) dan **`SMCStrategy`** (*Smart Money Concepts*: BOS, CHoCH, FVG, Order Block) di atas `BaseStrategy`.
- Dukungan akun MT5 bertipe **Netting / Exchange**.
- *Auto High-Impact News Filter* (kalender ekonomi CPI/NFP/FOMC otomatis).
- *Trailing Stop* / *Auto Breakeven* bertingkat & *Partial Close* otomatis.
- Trigger *backtest* langsung dari Web/HP via FastAPI + Cloudflare Tunnel.
- Push Notification native via Firebase Cloud Messaging (FCM) & Multi-user SaaS.

---

## 4. Spesifikasi Fungsional Mendalam

### 4.1 Strategi MVP: `SnRMultiTFStrategy` (Multi-Timeframe, Anti-Repaint & Anti Re-Entry Loop)
1. **Higher Timeframe (HTF: H1 atau H4, dalam True UTC):**
   - Deteksi *Swing High* dan *Swing Low* berbasis fractal simetris `N` bar kiri & `N` bar kanan (default `N = 3`). Sebuah swing **baru berstatus valid pada waktu `confirmed_at = bar[i + N].close_time`** (mencegah *look-ahead bias* 100%).
   - Pengelompokan level *Swing* dalam toleransi `zone_padding_atr` (default `0.25 x ATR(14)` HTF) dengan minimal `min_touches` (default `2`).
   - **Aturan Invalidation Zona:** Zona Support dianggap *broken/invalid* jika candle HTF (atau LTF sesuai config) ditutup di bawah batas bawah zona minus buffer; sebaliknya untuk Resistance.
   - Penyaringan bias tren opsional via `EMA(50)` / `EMA(200)` HTF.
2. **Lower Timeframe (LTF: M15, dalam True UTC) - Pemicu Entry:**
   - Evaluasi sinyal hanya dijalankan **on bar close M15** dengan proteksi `last_processed_bars` (mencegah eksekusi ganda setelah restart).
   - **Guard Kualitas Candle:** Abaikan candle *zero-range* (`high == low`) atau candle terlalu kecil (`(high - low) < min_candle_atr_mult * ATR(14)`).
   - **Kondisi BUY:** Harga menyentuh Zona Support aktif dan candle M15 ditutup dengan pola *bullish rejection* (wick bawah `>= 50%` rentang candle) atau *bullish engulfing*.
   - **Kondisi SELL:** Harga menyentuh Zona Resistance aktif dan candle M15 ditutup dengan pola *bearish rejection* atau *bearish engulfing*.
   - **Anti Re-Entry Loop Guard:**
     - `max_trades_per_zone` (default `1` trade per zona aktif sampai zona diuji ulang setelah keluar atau terbentuk zona baru).
     - `cooldown_bars_after_sl` (default `4` bar M15 = 1 jam jeda pada simbol yang sama setelah terkena SL).
3. **Kalkulasi SL, TP, dan Bid/Ask Parity:**
   - **BUY:** Entry diestimasi/dieksekusi di **ASK**; SL berada di bawah batas Zona Support (`- sl_buffer_atr`) dan terpicu oleh harga **BID**; TP terpicu oleh **BID**.
   - **SELL:** Entry di **BID**; SL berada di atas batas Zona Resistance (`+ sl_buffer_atr`) dan terpicu oleh **ASK** (memperhitungkan spread aktual!); TP terpicu oleh **ASK**.
   - Jika jarak `TP / SL` setelah memperhitungkan spread aktual menghasilkan RR `< min_rr_ratio` (default `2.0`), sinyal **ditolak/SKIP**.

### 4.2 Hard Risk Management Engine (8 Gerbang, Prop-Firm Friendly)
Setiap sinyal `BUY`/`SELL` wajib lulus seluruh 8 gerbang di `RiskManager` sebelum menyentuh MT5:

| # | Gerbang Validasi | Default Config (Dinamis di DB) | Aksi Jika Gagal |
| :-: | :--- | :--- | :--- |
| 1 | **Bot, Preflight & Algo Guard** | `is_running = true`, `circuit_breaker = false`, `margin_mode = HEDGING`, `algo_trading_allowed = true` | Tolak sinyal, log alasan + alert Telegram jika `10027` / Algo mati. |
| 2 | **Session & Rollover Filter** | True UTC -> `zoneinfo` (`Asia/Tokyo`, `Europe/London`, `America/New_York`); toggle terpisah XAUUSD vs BTCUSD + `blackout_windows` | Tolak sinyal, log `OUTSIDE_SESSION` / `BLACKOUT_WINDOW`. |
| 3 | **Spread Guard** | Per simbol: XAUUSD `<= 35 points`, BTCUSD `<= 150 points` (editable di DB) | Tolak sinyal, log `SPREAD_TOO_HIGH`. |
| 4 | **2-Tier Max Daily Loss** | Basis dinamis `daily_dd_basis` (`MAX_BALANCE_EQUITY` default untuk Prop-Firm, atau `EQUITY`/`BALANCE`). **Tier 1 Soft Pause:** `2.2%` (blokir entry baru). **Tier 2 Hard Liquidate:** `2.7%` (buffer sebelum limit `3.0%`; otomatis tutup semua posisi bot bila `auto_close_on_daily_cb = true`) | Tier 1: Pause entry + Telegram `WARN`. Tier 2: Liquidate posisi bot + `CIRCUIT_BREAKER_TRIPPED` + Telegram `CRITICAL`. |
| 5 | **Max Overall Drawdown** | Default `8.0%` dari *Initial Balance* (`STATIC`) atau *High-Water Mark* (`TRAILING_HWM`), menggunakan True Equity (termasuk swap & estimasi komisi) | Aktifkan `CIRCUIT_BREAKER_TRIPPED`, auto-close posisi bot (`auto_close_on_overall_cb = true`), alert Telegram `CRITICAL`. |
| 6 | **Max Open Positions** | Default `2` total aktif di akun (dan maks `1` per simbol) | Tolak sinyal, log `MAX_POSITIONS_REACHED`. |
| 7 | **Dynamic Position Sizing** | Mode `RISK_PERCENT` (default `0.5%`, maks aman `1.0%`) atau `FIXED_LOT`. Hitung loss per 1.0 lot via `mt5.order_calc_profit()` + estimasi komisi *round-trip* | Bulatkan lot ke bawah sesuai `volume_step`, clamp ke `[volume_min, volume_max]`. Jika lot terhitung `< volume_min`, tolak sinyal agar risiko tidak membengkak! |
| 8 | **Free Margin & Margin Level Guard** | Hitung `mt5.order_calc_margin()`; `required_margin <= free_margin * max_margin_usage_pct` (default `50%`) dan proyeksi `margin_level >= min_margin_level_pct` (default `300%`) | Tolak sinyal, log `INSUFFICIENT_MARGIN_GUARD` (cegah `10019 NO_MONEY` & *Stop-Out* terutama di BTCUSD leverage kecil). |

### 4.3 Manajemen Perintah Jarak Jauh & Staleness Guard
- Perintah (`START`, `PAUSE`, `PANIC_CLOSE_BOT`, `PANIC_CLOSE_ALL`, `CLOSE_TICKET`, `RELOAD_CONFIG`, `RESET_CB`, `SYNC_NOW`) menggunakan `idempotency_key` (UUID) dan `expires_at` (TTL `60 detik` untuk `PANIC_CLOSE_*` / `CLOSE_TICKET`, `120 detik` untuk lainnya).
- Status perintah mencakup **`PENDING -> ACK -> EXECUTED | PARTIAL_FAILED | FAILED | EXPIRED`**.
- **Aturan `PARTIAL_FAILED`:** Jika `PANIC_CLOSE_*` menutup sebagian posisi namun gagal pada posisi lain (misal XAUUSD `10018 MARKET_CLOSED` atau `10029 FROZEN` setelah 3x retry), bot tetap **memaksa `is_running = false`**, mencatat detail tiket berhasil & gagal di `result_payload`, menandai status `PARTIAL_FAILED`, dan mengirim alert Telegram `CRITICAL`.
- **Aturan Anti-Stale:** Jika bot menyala kembali setelah `expires_at` lewat, perintah lama **wajib ditandai `EXPIRED`** dan tidak pernah dieksekusi telat.

### 4.4 Modul Barakah Profit-Sharing Journal (50% Owner : 50% Dana Infaq)
Terinspirasi oleh semangat amanah sosial Ir. Sholah Athiyah (Mesir) dan disusun dengan landasan dalil shahih serta rambu fikih pada [SHARIA_GUIDE.md](./SHARIA_GUIDE.md):
1. **Prinsip Komitmen (`'Azam` bukan Nazar):** Di UI dijelaskan secara eksplisit sebagai komitmen anggaran sedekah sukarela (`'azam`) agar sesuai adab fikih, sekaligus dilengkapi pengingat cek **Swap-Free** (`swap == 0` guard/warning jika terdeteksi biaya swap pada trade).
2. **Rumus Keadilan Bagi Hasil (High-Water Mark Net Realized Profit):**
   - Dihitung pada akhir periode rekap (Mingguan / Bulanan / saat *Withdrawal*, dapat dikonfigurasi di DB).
   - `allocatable_profit = max(0, cumulative_realized_net_pnl - profit_sharing_hwm)`.
   - Jika `allocatable_profit > 0`: `owner_share = allocatable_profit * (owner_pct / 100)` (default `50%`), `charity_share = allocatable_profit * (charity_pct / 100)` (default `50%`), lalu `profit_sharing_hwm` naik ke `cumulative_realized_net_pnl` baru.
   - Jika periode rugi (*drawdown*), alokasi = `0` dan kerugian harus tertutup terlebih dahulu pada periode berikutnya sebelum bagi hasil baru dihitung.
3. **5 Pos Penyaluran Dinamis (100% dari Porsi 50% Infaq, Rujukan QS. Al-Baqarah: 215 & Hadits Shahih):**
   - Pos 1: **Orang Tua & Kerabat Dekat** (`25%`) - QS. Al-Baqarah: 215, HR. Bukhari 1427 & 1461.
   - Pos 2: **Fakir, Miskin & Janda Dhuafa** (`30%`) - QS. Al-Baqarah: 215, QS. At-Taubah: 60, HR. Bukhari 5353.
   - Pos 3: **Anak Yatim & Pendidikan / Ilmu** (`25%`) - QS. Al-Baqarah: 215, HR. Bukhari 5304.
   - Pos 4: **Sedekah Jariyah & Wakaf Produktif** (`15%`) - HR. Muslim 1631.
   - Pos 5: **Darurat & Ibnu Sabil** (`5%`) - QS. Al-Baqarah: 215.
4. **Pelacakan Penyaluran Nyata:** Mencatat saldo `READY_TO_DISBURSE` vs `DISBURSED` per pos, tanggal salur, penerima/lembaga, metode/catatan, serta rekap kumulatif (terpisah antara akun `DEMO` untuk simulasi vs `LIVE`/`PROP_FIRM` untuk pencatatan riil).

---

## 5. User Stories & Acceptance Criteria

### Epic 1: Core Bot Engine, Preflight & 8-Gate Risk Guard
- **US-1.1 (Preflight & Dynamic Broker Normalization):** Sebagai trader, saya ingin bot memverifikasi akun MT5 sebelum berjalan dan membaca seluruh spesifikasi simbol dinamis agar tidak pernah salah akun atau gagal `10030 INVALID_FILL`.
  - **Given** bot startup terhubung ke terminal MT5,
  - **When** state masuk `PREFLIGHT_RECONCILE`,
  - **Then** bot memverifikasi `(mt5_login, mt5_server)` cocok dengan DB, `margin_mode == RETAIL_HEDGING`, `trade_allowed & trade_expert == true`, mendeteksi `filling_mode` bitmask, `stops_level`, & `freeze_level` per simbol, serta merekonsiliasi deal selama downtime sebelum boleh masuk `RUNNING` (atau bertahan di `PAUSED` bila `safe_boot_paused = true`).
- **US-1.2 (2-Tier Prop-Firm Daily Loss Circuit Breaker):** Sebagai trader prop-firm, saya ingin bot berhenti entry saat rugi harian mencapai `2.2%` dan melikuidasi posisi bot saat mencapai `2.7%` berbasis `max(daily_start_balance, daily_start_equity)` agar batas `3.0%` prop-firm tidak tertembus.
  - **Given** `daily_dd_basis = MAX_BALANCE_EQUITY`, basis `$10,000`, `soft_pause = 2.2%`, `hard_close = 2.7%`,
  - **When** true floating + realized daily loss (termasuk swap & estimasi komisi) mencapai `-$270`,
  - **Then** bot segera menutup seluruh posisi ber-`magic_number` bot, masuk `CIRCUIT_BREAKER_TRIPPED`, memperbarui Supabase, dan mengirim alert Telegram `CRITICAL`.
- **US-1.3 (True UTC & DST-Aware Session Filter):** Sebagai trader, saya ingin data candle server broker dinormalisasi ke True UTC sehingga filter sesi London/NY selalu tepat meski broker memakai EET/EEST atau terjadi transisi DST.
  - **Given** server broker memakai UTC+2 (musim dingin) dan XAUUSD hanya aktif London+NY,
  - **When** candle M15 masuk pada hari Sabtu pukul 14:00 WIB,
  - **Then** timestamp dinormalisasi ke True UTC, sinyal XAUUSD diblokir (`OUTSIDE_SESSION`), sedangkan evaluasi BTCUSD (`trade_24_7 = true`) tetap berjalan.

### Epic 2: Supabase Command Bus, Anti-Stale & Monitoring
- **US-2.1 (Server-Side Staleness Guard):** Sebagai trader, saya ingin status bot (`ONLINE / DEGRADED / OFFLINE`) tetap akurat meski jam di HP saya meleset beberapa menit.
  - **Given** bot terakhir mengirim *heartbeat* `80 detik` lalu menurut waktu server PostgreSQL (`staleness_seconds > 75`),
  - **When** saya membuka Dashboard Web atau Flutter App,
  - **Then** indikator tampil merah **`OFFLINE (80s)`** dan tombol `PANIC CLOSE` menampilkan peringatan bahwa bot tidak terjangkau.
- **US-2.2 (Safe Pause & Partial Panic Handling):** Sebagai trader, saya ingin bisa menjeda bot tanpa menutup posisi aktif, dan mendapat laporan jujur jika `PANIC_CLOSE_ALL` hanya berhasil menutup sebagian posisi saat pasar Gold tutup akhir pekan.
  - **Given** akun memiliki 1 posisi BTCUSD (buka) dan 1 posisi XAUUSD (pasar tutup akhir pekan),
  - **When** saya mengirim `PANIC_CLOSE_ALL`,
  - **Then** bot menutup BTCUSD, mendeteksi `10018 MARKET_CLOSED` pada XAUUSD, langsung mengubah `is_running = false`, menandai command `PARTIAL_FAILED` lengkap dengan daftar tiket gagal, dan mengirim alert Telegram `CRITICAL`.

### Epic 3: Web Dashboard Nuxt 3, Mobile Flutter & 3 Tema UI
- **US-3.1 (Multi-Theme Responsive Switch):** Sebagai trader, saya ingin mengganti antara tema **Pixel 8-Bit**, **Pro Dark Terminal**, dan **Clean Modern Fintech** secara mulus baik di desktop maupun layar HP `360px`.
  - **Given** saya membuka Dashboard di layar lebar `360px` dengan tema `Pixel 8-Bit`,
  - **When** halaman di-render,
  - **Then** tidak ada *horizontal overflow*, daftar posisi tampil sebagai *stacked cards*, *Daily DD Budget* tampil sebagai **HP Bar RPG** lengkap dengan countdown reset server vs WIB, dan pilihan tema tersimpan di `user_preferences`.

- **US-3.2 (Barakah 50/50 Profit-Sharing Journal & Penyaluran):** Sebagai trader, saya ingin sistem menghitung otomatis pembagian 50% porsi pribadi dan 50% dana infaq dari Net Realized Profit di atas High-Water Mark serta membagi otomatis ke 5 pos penyaluran agar transparan, adil, dan mudah dicatat saat disalurkan.
  - **Given** akun memiliki HWM sebelumnya `$0`, minggu 1 rugi `-$100`, dan minggu 2 untung `+$300` (kumulatif `+$200`),
  - **When** rekap periode minggu 2 dijalankan,
  - **Then** alokasi dihitung dari `+$200` (bukan `+$300`), menghasilkan `$100` Owner Share dan `$100` Dana Infaq yang terbagi otomatis ke 5 pos (`$25` Kerabat, `$30` Fakir/Miskin/Janda, `$25` Yatim/Pendidikan, `$15` Jariyah, `$5` Darurat/Ibnu Sabil), dan saya dapat menandai masing-masing pos sebagai `DISBURSED` beserta catatan penyalurannya.

---

## 6. Spesifikasi Desain UI/UX & 3 Tema (Visual-First)

### 6.1 Layout Utama Dashboard (Desktop Wireframe & Mobile `< 640px` Behavior)
```text
+------------------------------------------------------------------------------+
| [TradeFX]  Account: [FTMO 10K #123 v]  Status: (*) ONLINE 6s | Algo: ON      |
|                                        Theme: [Pixel | Dark | Fintech]       |
+------------------------------------------------------------------------------+
|  EQUITY          |  DAILY PnL (Net)  |  DAILY DD BUDGET  |  ACTIVE / WINRATE |
|  $10,420.50      |  +$145.20 (+1.4%) |  [######....] 62% |  1 Open / 58.3%   |
|                  |  incl. swap+comm  |  Reset in 05h 12m |                   |
+------------------+-------------------+-------------------+-------------------+
|  BOT CONTROL PANEL                           |  SESSION & SYMBOL GUARD       |
|  [ PAUSE BOT ]  [ SYNC ]  [ ! PANIC CLOSE ]  |  XAUUSD: London+NY (Sp: 18pt) |
|  Strategy: SnR_v1 | Risk: 0.5%/trade         |  BTCUSD: 24/7 ON   (Sp: 85pt) |
+----------------------------------------------+-------------------------------+
|  EQUITY CURVE (7D / 30D / ALL - server downsampled)                          |
|  10.5k |                  ___/---                                            |
|  10.0k |_____/\___/------/                                                   |
+----------------------------------------------+-------------------------------+
|  OPEN POSITIONS (Magic #8801) & RECENT TRADES [TZ: WIB UTC+7]                |
|  [XAUUSD] BUY 0.05 | Entry 2642.50 | SL 2635.00 | TP 2657.50 | +$42.50 [X]   |
+------------------------------------------------------------------------------+
```
- **Aturan Mobile (`>= 360px` & `< 640px`):** KPI cards menjadi grid 2x2, tabel *Open Positions* & *Trade Journal* berubah menjadi *stacked cards* bebas overflow horizontal, dan label panjang pada Tema Pixel disingkat rapi (`DD HP`, `CB TRIP`).
- **State UI Wajib:** `NEVER_CONNECTED` (bot baru dibuat, belum pernah heartbeat), `ONLINE` (`<= 35s`), `DEGRADED` (`36-75s`), `OFFLINE` (`> 75s`), banner peringatan merah `ALGO_TRADING_DISABLED`, *Empty State* (0 akun / 0 trade), *Command Lifecycle Badge* (`PENDING -> ACK -> EXECUTED / PARTIAL_FAILED / EXPIRED`), dan *Offline/Reconnecting Banner* + auto-refresh saat `AppLifecycleState.resumed` di Flutter.

### 6.2 Matriks Design Token 3 Tema (SSOT: `packages/design-tokens/themes.json`)

| Dimensi Desain | Tema 1: Pixel / Retro 8-Bit (Fungsional Ringan) | Tema 2: Pro Dark Terminal | Tema 3: Clean Modern Fintech |
| :--- | :--- | :--- | :--- |
| **Background / Surface** | `#1A1C2C` / `#262B44` | `#0B0E11` / `#131722` | `#F8FAFC` / `#FFFFFF` |
| **Profit / Loss / Accent** | `#38B764` / `#E43B44` / `#FEAE34` | `#00C087` / `#F6465D` / `#F0B90B` | `#16A34A` / `#DC2626` / `#2563EB` |
| **Tipografi** | `Press Start 2P` (hanya header/badge singkat) + `Silkscreen` / `JetBrains Mono` (`tabular-nums` untuk harga & tabel) | `Inter` + `JetBrains Mono` (`tabular-nums`) | `Plus Jakarta Sans` + `Inter` (`tabular-nums`) |
| **Border & Radius** | `0px`, `2px solid`, *hard pixel shadow* (`3px 3px 0 #0D0E15`) | `4px`, `1px solid #2A2E39`, flat high-density | `12px-16px`, `1px solid #E2E8F0`, *soft shadow* |
| **Elemen DD & Status** | **Daily DD = HP Bar RPG** bersegmen; badge (`HUNTING`, `RESTING`, `SHIELDED`, `KO`) | Linear high-contrast bar + label teknis (`ACTIVE`, `PAUSED`, `CB_TRIP`, `OFFLINE`) | Pill badge minimalis + bar lembut + persentase sisa aman |
| **Aksesibilitas** | WCAG AA (`>= 4.5:1` teks normal, `>= 3:1` komponen besar), 0 overflow di `360px` | WCAG AA tinggi, nyaman untuk sesi malam | WCAG AA tinggi, optimal di layar HP luar ruangan |

---

## 7. Non-Functional Requirements (NFR)

1. **Keamanan & Privasi:**
   - Password MT5 hanya disimpan lokal di `apps/bot-engine/.env` (`.gitignore`), **tidak pernah disimpan ke Supabase**.
   - `SUPABASE_SERVICE_ROLE_KEY` hanya untuk `bot-engine`; Web/Mobile hanya memakai `SUPABASE_ANON_KEY` + JWT user + RLS ketat (`bot_commands` append-only bagi client, `trades`/`bot_heartbeats`/`account_runtime_state` read-only bagi client).
   - Validasi ketat `strategy_params` menggunakan **Pydantic v2** di bot; config tidak valid ditolak tanpa mematikan config lama yang berjalan.
2. **Keandalan & Toleransi Gangguan:**
   - *Auto-reconnect* ke MT5 & Supabase dengan *exponential backoff* (`2s -> 4s -> 8s -> max 60s`).
   - Hard SL/TP selalu ditempatkan di server broker MT5.
   - Bot memakai **Windows Named Mutex / lockfile** + **DB Instance Lease** untuk mencegah *split-brain* dual instance.
3. **Performa & Batasan Zero-Cost Free Tier:**
   - RAM Python Engine `< 300 MB` per worker.
   - Data OHLCV disimpan lokal (`.parquet`), *equity snapshot* tiap `15 menit`, heartbeat tiap `15 detik` (`30 detik` saat idle/paused).
   - Subscription Realtime di Web/Flutter hanya untuk `account_id` yang dipilih & otomatis *pause* saat tab/app di-background agar total pesan `< 30%` kuota Free Tier (`2 juta pesan/bulan`).
   - Query *Equity Curve* memakai RPC downsampling server-side (`15m` untuk `7D`, `1h` untuk `30D`, `1d` untuk `ALL`).

---

## 8. Roadmap Pengerjaan 4 Fase & Gerbang Kualitas

| Fase | Fokus Utama | Deliverable Terukur | Kriteria Lulus (Exit Gate) |
| :--- | :--- | :--- | :--- |
| **Fase 1: Core Engine & Backtester** | Fondasi Python + 1-Process MT5 Connector + Preflight + 8-Gate `RiskManager` + `DSTSessionFilter` (True UTC) + `SnRMultiTFStrategy` + Custom Pandas Backtester | Engine CLI di PC lokal (akun Demo Hedging), cache `.parquet` XAUUSD & BTCUSD, laporan backtest 6-12 bulan (with spread+comm+slippage) | Unit test mock MT5 lulus 100% (filling mode, hedging guard, margin guard, 2-Tier CB, DST, anti-repaint, anti-reentry loop); eksekusi & close demo sukses dengan `magic_number`. |
| **Fase 2: Jembatan Data & Alert** | Migrasi SQL Supabase + RLS + `account_runtime_state` + Atomic RPC `claim_pending_commands` + Heartbeat `15s` + Telegram Async Queue | DB Supabase aktif, bot sinkron real-time, remote `PAUSE`/`PANIC_CLOSE` + `PARTIAL_FAILED` jalan | Perintah `PAUSE` tereksekusi `<= 5s`; simulasi dual-instance ditolak lock; simulasi offline membuktikan perintah `EXPIRED`; 0 kebocoran kredensial. |
| **Fase 3A: Web Dashboard (Nuxt 3)** | UI referensi utama + Auth + Monitoring + Kontrol + Config + Trade Journal (`display_timezone`) + 3 Tema UI | Deploy gratis Cloudflare Pages / Vercel dengan Pixel, Dark Terminal, & Clean Fintech | Login & RLS terverifikasi; E2E test ganti 3 tema, ubah config, pause, panic close 2-step, status `OFFLINE`/`ALGO_DISABLED`, 0 overflow di `360px`. |
| **Fase 3B: Mobile App (Flutter)** | Aplikasi Android dengan paritas kontrak data, offline cache/resume, background pause Realtime & 3 Tema UI (`ThemeExtension`) | APK rilis lokal / GitHub Actions | Seluruh aksi utama sinkron real-time dengan Web Nuxt & Bot Engine tanpa melampaui estimasi kuota Realtime. |
| **Fase 4: Forward Testing (2-4 Minggu)** | Uji stabilitas real-time akun Demo (PC lokal / Broker Free VPS) | Log *forward test* 14-30 hari untuk XAUUSD & BTCUSD + audit *slippage*, *spread*, dan paritas vs backtest | Uptime `>= 98%`, 0 bug *double execution*, 0 pelanggaran *Daily DD*, deviasi backtest vs live terdokumentasi jujur sebelum akun Live / Prop-Firm. |
