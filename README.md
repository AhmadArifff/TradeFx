# TradeFX - Zero-Cost MT5 Automated Trading Ecosystem & Barakah 50/50 Journal

Ekosistem robot trading **MetaTrader 5 (MT5)** lintas-platform (Windows Python Engine + Web Nuxt 3 + Mobile Flutter Android) dengan biaya infrastruktur **Rp 0**, arsitektur **Outbound-Only Supabase Command Bus** (0 port terbuka di PC/VPS trading), **8-Gate Prop-Firm Friendly Risk Engine**, **3 Tema UI** (**Pixel 8-Bit**, **Pro Dark Terminal**, **Clean Fintech**), serta **Barakah 50/50 Profit-Sharing Journal** berbasis High-Water Mark & urutan penyaluran QS. Al-Baqarah: 215.

---

## Struktur Monorepo

```text
TradeFX/
├── docs/
│   ├── PRD.md                    # Spesifikasi produk v1.2.0
│   ├── ARCHITECTURE.md           # Arsitektur Command Bus, 1-Process MT5, State Machine
│   ├── DATABASE_SCHEMA.md        # ERD, 16 tabel PostgreSQL + RLS + RPC
│   └── SHARIA_GUIDE.md           # Dalil shahih terverifikasi & 3 rambu fikih
├── supabase/
│   ├── migrations/               # SQL migrasi 16 tabel, RLS, View, & Atomic RPC
│   └── seed.sql                  # Seed strategy_catalog (SNR_MULTI_TF_V1)
├── packages/
│   └── design-tokens/themes.json # SSOT Design DNA 3 tema (Web Nuxt & Flutter)
├── apps/
│   ├── bot-engine/               # Python 3.12 + MT5 Native + 8-Gate Risk + Event Backtester
│   ├── web-nuxt/                 # Nuxt 3 SPA + Tailwind + Pinia + Supabase (Cloudflare Pages)
│   └── mobile-flutter/           # Flutter Android + ThemeExtension + Supabase
└── .github/workflows/            # CI (pytest, Nuxt generate) & Free Android APK Builder
```

---

## Quick Start Lokal

### 1. Python Bot Engine (`apps/bot-engine`, Windows Native MT5)
Salin `.env.example` ke `.env`, isi kredensial lokal MT5 & `SUPABASE_SERVICE_ROLE_KEY`, lalu jalankan:
```powershell
cd apps/bot-engine
uv venv --python 3.12 .venv
uv pip install --python .venv\Scripts\python.exe -e ".[dev]"

.venv\Scripts\tradefx.exe preflight
.venv\Scripts\tradefx.exe fetch-data --bars 10000
.venv\Scripts\tradefx.exe compare --symbol BTCUSD --balance 10000
.venv\Scripts\tradefx.exe backtest --strategy SMC_V1 --symbol BTCUSD --auto-be 1.0 --balance 10000
.venv\Scripts\tradefx.exe test-telegram
.venv\Scripts\tradefx.exe run
```

### 1B. Menjalankan 24/7 Forward Test (Windows Watchdog + Task Scheduler, Rp 0)
```powershell
cd apps/bot-engine
# Uji self-check watchdog
powershell -ExecutionPolicy Bypass -File .\scripts\run_watchdog.ps1 -CheckOnly

# Daftarkan auto-start otomatis saat Windows logon
powershell -ExecutionPolicy Bypass -File .\scripts\install_task_scheduler.ps1
```

### 2. Web Dashboard Nuxt 3 (`apps/web-nuxt`)
Salin `.env.example` ke `.env` (hanya `NUXT_PUBLIC_SUPABASE_URL` & `NUXT_PUBLIC_SUPABASE_ANON_KEY`):
```powershell
cd apps/web-nuxt
pnpm install
pnpm dev
```

### 3. Deploy Gratis Web ke Cloudflare Pages
- Hubungkan repo GitHub `AhmadArifff/TradeFx` ke Cloudflare Pages.
- **Root directory:** `apps/web-nuxt`
- **Build command:** `pnpm install && pnpm generate`
- **Build output directory:** `.output/public`
- **Environment variables:** `NUXT_PUBLIC_SUPABASE_URL`, `NUXT_PUBLIC_SUPABASE_ANON_KEY`

### 4. Build Gratis Android APK (`apps/mobile-flutter`)
- Buka tab **GitHub Actions -> TradeFX CI & Android APK Builder** (tambahkan repo secrets `SUPABASE_URL` & `SUPABASE_ANON_KEY`), lalu unduh artifact `tradefx-android-apk`.
- Atau build lokal bila Flutter SDK sudah terpasang:
  ```powershell
  cd apps/mobile-flutter
  flutter create --platforms=android .
  flutter pub get
  flutter build apk --release --dart-define=SUPABASE_URL=https://... --dart-define=SUPABASE_ANON_KEY=...
  ```

---

## Branching Model
- **`dev`**: Branch aktif pengembangan harian & QA.
- **`main`**: Branch rilis produksi (di-merge dari `dev` setelah seluruh tes & uji lapangan lulus).
