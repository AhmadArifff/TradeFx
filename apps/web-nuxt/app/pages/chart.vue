<script setup lang="ts">
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Clock,
  Compass,
  Crosshair,
  Layers,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  SlidersHorizontal,
  Sparkles,
  TrendingDown,
  TrendingUp,
} from 'lucide-vue-next'
import type { MarketAnalysisSnapshot, TimeframeCode } from '~/types/database'
import {
  buildDefaultRrBox,
  createManualRrBox,
  evaluateRrPosition,
  type RrPositionBox,
} from '~/utils/rrPositionEval'

const ALL_TIMEFRAMES: Array<{ code: TimeframeCode; label: string }> = [
  { code: 'M1', label: '1m' },
  { code: 'M3', label: '3m' },
  { code: 'M5', label: '5m' },
  { code: 'M15', label: '15m' },
  { code: 'M30', label: '30m' },
  { code: 'H1', label: '1H' },
  { code: 'H4', label: '4H' },
  { code: 'D1', label: '1D' },
]

const {
  activeAccount,
  botConfig,
  trades,
  marketSnapshots,
  displayTimezone,
  sendCommand,
  loadAccountDashboard,
} = useTradefxData()

const selectedSymbol = ref<'BTCUSD' | 'XAUUSD'>('BTCUSD')
const selectedTimeframe = ref<TimeframeCode>('M15')
const showZones = ref(true)
const showEma = ref(true)
const showEntryPlan = ref(true)
const showForecast = ref(true)
const showRrBox = ref(true)
const showOrders = ref(true)
const highlightedZoneId = ref<string | null>(null)
const syncing = ref(false)
const rrBox = ref<RrPositionBox | null>(null)
const isManualRrBox = ref(false)

const TF_SECONDS_MAP: Record<TimeframeCode, number> = {
  M1: 60,
  M3: 180,
  M5: 300,
  M15: 900,
  M30: 1800,
  H1: 3600,
  H4: 14400,
  D1: 86400,
}

const currentSnapshot = computed<MarketAnalysisSnapshot | null>(() => {
  const exact = marketSnapshots.value.find(
    (s) => s.canonical_symbol === selectedSymbol.value && s.timeframe === selectedTimeframe.value,
  )
  if (exact) return exact
  return marketSnapshots.value.find((s) => s.canonical_symbol === selectedSymbol.value) || null
})

watch(selectedSymbol, () => {
  highlightedZoneId.value = null
})

const summary = computed(() => currentSnapshot.value?.analysis_summary_json || null)
const entryPlan = computed(() => summary.value?.entry_plan || null)
const forecast = computed(() => summary.value?.forecast || null)

const currentBarSeconds = computed(
  () => TF_SECONDS_MAP[currentSnapshot.value?.timeframe || selectedTimeframe.value] || 900,
)

const rrOutcome = computed(() => {
  if (!rrBox.value || !currentSnapshot.value) return null
  return evaluateRrPosition(
    currentSnapshot.value.candles_json,
    rrBox.value,
    Number(currentSnapshot.value.point_size),
  )
})

function resetRrBoxToPrediction() {
  isManualRrBox.value = false
  if (!currentSnapshot.value) {
    rrBox.value = null
    return
  }
  rrBox.value = buildDefaultRrBox(
    currentSnapshot.value.candles_json,
    entryPlan.value,
    forecast.value,
    symbolOpenTrades.value,
    currentBarSeconds.value,
    currentSnapshot.value.price_digits,
  )
}

function spawnManualRr(side: 'BUY' | 'SELL') {
  if (!currentSnapshot.value) return
  showRrBox.value = true
  isManualRrBox.value = true
  const targetRr = Number(botConfig.value?.min_rr_ratio || 1.5)
  rrBox.value = createManualRrBox(
    side,
    currentSnapshot.value.candles_json,
    currentBarSeconds.value,
    currentSnapshot.value.price_digits,
    targetRr,
  )
}

function handleRrBoxDrag(updated: RrPositionBox) {
  isManualRrBox.value = true
  rrBox.value = updated
}

watch(
  () => [selectedSymbol.value, selectedTimeframe.value],
  () => {
    isManualRrBox.value = false
    nextTick(() => resetRrBoxToPrediction())
  },
)

watch(
  () => currentSnapshot.value?.updated_at,
  () => {
    if (!isManualRrBox.value) {
      resetRrBoxToPrediction()
    }
  },
  { immediate: true },
)

function formatCheckpointTime(unixSec: number): string {
  try {
    const tf = currentSnapshot.value?.timeframe || selectedTimeframe.value
    const isDaily = tf === 'D1'
    const isH4 = tf === 'H4'
    return new Intl.DateTimeFormat('id-ID', {
      timeZone: displayTimezone.value || 'Asia/Jakarta',
      ...(isDaily
        ? { day: '2-digit', month: 'short' }
        : isH4
          ? { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit', hour12: false }
          : { hour: '2-digit', minute: '2-digit', hour12: false }),
    }).format(new Date(unixSec * 1000))
  } catch {
    return '-'
  }
}

const riskBadgeClass = computed(() => {
  const g = entryPlan.value?.grade
  if (g === 'LOW_RISK') return 'bg-profit/20 border-profit text-profit'
  if (g === 'MEDIUM_RISK') return 'bg-warning/20 border-warning text-warning'
  return 'bg-loss/20 border-loss text-loss'
})

const symbolOpenTrades = computed(() =>
  trades.value.filter(
    (t) => t.status === 'OPEN' && t.canonical_symbol === selectedSymbol.value,
  ),
)

const biasBadgeClass = computed(() => {
  const bias = summary.value?.htf_bias
  if (bias === 'BULL') return 'border-profit text-profit'
  if (bias === 'BEAR') return 'border-loss text-loss'
  return 'border-subtle text-muted'
})

const verdictBannerClass = computed(() => {
  if (!summary.value) return 'border-subtle bg-elevated text-secondary'
  if (summary.value.market_closed_weekend) return 'border-info bg-elevated text-info'
  if (summary.value.news_blocked || !summary.value.spread_ok) return 'border-warning bg-elevated text-warning'
  if (summary.value.signal_action === 'BUY') return 'border-profit bg-elevated text-profit'
  if (summary.value.signal_action === 'SELL') return 'border-loss bg-elevated text-loss'
  return 'border-accent bg-elevated text-primary'
})

function formatUpdatedAt(iso: string | undefined): string {
  if (!iso) return '-'
  try {
    return new Intl.DateTimeFormat('id-ID', {
      timeZone: displayTimezone.value || 'Asia/Jakarta',
      day: '2-digit',
      month: 'short',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      hour12: false,
    }).format(new Date(iso))
  } catch {
    return iso
  }
}

async function triggerSyncChart() {
  syncing.value = true
  try {
    await sendCommand('SYNC_NOW', {}, 60)
    setTimeout(() => {
      loadAccountDashboard()
    }, 3000)
  } finally {
    syncing.value = false
  }
}
</script>

<template>
  <div class="space-y-4">
    <!-- Top Header & Symbol / TF Controls -->
    <div class="flex flex-wrap items-center justify-between gap-3">
      <div>
        <h1 class="tfx-heading text-base font-bold">Chart &amp; Zone Analysis</h1>
        <p class="text-xs text-muted">
          Visualisasi candlestick MT5 asli + kotak zona anti-repaint dari strategi aktif
          <strong class="text-primary tfx-num">{{ botConfig?.strategy_code || 'SMC_V1' }}</strong>.
        </p>
      </div>

      <div class="flex flex-wrap items-center gap-2">
        <!-- Symbol Switcher -->
        <div class="flex items-center bg-surface border border-subtle rounded-btn p-0.5 text-xs">
          <button
            v-for="sym in (['BTCUSD', 'XAUUSD'] as const)"
            :key="sym"
            type="button"
            class="px-3 py-1.5 rounded-btn font-bold tfx-num min-h-[36px]"
            :class="selectedSymbol === sym ? 'bg-accent text-accent-fg' : 'text-secondary hover:text-primary'"
            @click="selectedSymbol = sym"
          >
            {{ sym }}
          </button>
        </div>

        <!-- 8-Timeframe Switcher (1m..1D TradingView Parity) -->
        <div class="flex flex-wrap items-center bg-surface border border-subtle rounded-btn p-0.5 text-xs">
          <button
            v-for="tf in ALL_TIMEFRAMES"
            :key="tf.code"
            type="button"
            class="px-2 py-1.5 rounded-btn font-bold tfx-num min-h-[36px]"
            :class="selectedTimeframe === tf.code ? 'bg-elevated text-accent border border-subtle' : 'text-muted hover:text-primary'"
            @click="selectedTimeframe = tf.code"
          >
            {{ tf.label }}
          </button>
        </div>

        <button
          type="button"
          :disabled="syncing"
          class="tfx-btn px-3 py-1.5 bg-elevated text-primary text-xs font-semibold flex items-center gap-1.5 min-h-[38px]"
          @click="triggerSyncChart"
        >
          <RefreshCw class="w-3.5 h-3.5" :class="{ 'animate-spin': syncing }" />
          <span>Sync Chart</span>
        </button>

        <NuxtLink
          to="/config"
          class="tfx-btn px-3 py-1.5 bg-surface text-secondary hover:text-primary text-xs font-semibold flex items-center gap-1.5 min-h-[38px]"
        >
          <SlidersHorizontal class="w-3.5 h-3.5" />
          <span>Atur Strategi</span>
        </NuxtLink>
      </div>
    </div>

    <!-- Empty State -->
    <div v-if="!activeAccount" class="tfx-card p-6 text-center text-xs text-muted">
      Silakan selesaikan setup akun di halaman Cockpit terlebih dahulu.
    </div>

    <div v-else-if="!currentSnapshot" class="tfx-card p-6 sm:p-8 text-center space-y-3">
      <Compass class="w-8 h-8 mx-auto text-accent" />
      <h2 class="tfx-heading text-sm font-bold">Menunggu Snapshot Chart dari Bot Engine</h2>
      <p class="text-xs text-secondary max-w-md mx-auto">
        Pastikan <code>tradefx run</code> sedang aktif (ONLINE), lalu klik tombol <strong>Sync Chart</strong> untuk menarik 120 candle terbaru + zona aktif {{ selectedSymbol }}.
      </p>
      <button
        type="button"
        class="tfx-btn px-4 py-2 bg-accent text-accent-fg font-bold text-xs"
        @click="triggerSyncChart"
      >
        Tarik Data Chart Sekarang
      </button>
    </div>

    <!-- Main Chart + Analysis Sidebar Grid -->
    <div v-else class="grid grid-cols-1 xl:grid-cols-12 gap-4">
      <!-- Left 8 Cols: Interactive Lightweight Candlestick + Zone Marking -->
      <section class="tfx-card p-3 sm:p-4 xl:col-span-8 space-y-3 min-w-0">
        <!-- Chart Toolbar & Layer Toggles -->
        <div class="flex flex-wrap items-center justify-between gap-2 text-xs">
          <div class="flex flex-wrap items-center gap-2 tfx-num">
            <span class="font-bold text-sm">{{ currentSnapshot.broker_symbol }}</span>
            <span class="px-2 py-0.5 rounded-badge bg-elevated border border-subtle font-semibold">
              {{ currentSnapshot.timeframe }}
            </span>
            <span class="px-2 py-0.5 rounded-badge bg-elevated border border-subtle text-accent font-semibold">
              {{ currentSnapshot.strategy_code }}
            </span>
            <span v-if="summary" class="text-secondary">
              Bid <strong class="text-primary">{{ summary.current_bid }}</strong>
              &middot; Ask <strong class="text-primary">{{ summary.current_ask }}</strong>
            </span>
          </div>

          <div class="flex flex-wrap items-center gap-3 text-xs">
            <label class="inline-flex items-center gap-1.5 cursor-pointer select-none">
              <input v-model="showZones" type="checkbox" />
              <span>Zones ({{ currentSnapshot.zones_json.length }})</span>
            </label>
            <label class="inline-flex items-center gap-1.5 cursor-pointer select-none">
              <input v-model="showEma" type="checkbox" />
              <span>EMA {{ summary?.ema_period ?? 50 }}</span>
            </label>
            <label class="inline-flex items-center gap-1.5 cursor-pointer select-none">
              <input v-model="showEntryPlan" type="checkbox" />
              <span>Plan Entry</span>
            </label>
            <label class="inline-flex items-center gap-1.5 cursor-pointer select-none">
              <input v-model="showForecast" type="checkbox" />
              <span>Forecast Path</span>
            </label>
            <label class="inline-flex items-center gap-1.5 cursor-pointer select-none">
              <input v-model="showRrBox" type="checkbox" />
              <span>RR Box</span>
            </label>
            <label class="inline-flex items-center gap-1.5 cursor-pointer select-none">
              <input v-model="showOrders" type="checkbox" />
              <span>Open SL/TP ({{ symbolOpenTrades.length }})</span>
            </label>
          </div>
        </div>

        <!-- Interactive TradingView RR Position Toolbar -->
        <div class="flex flex-wrap items-center justify-between gap-2 bg-elevated px-3 py-2 rounded-btn border border-subtle text-xs">
          <div class="flex flex-wrap items-center gap-1.5">
            <span class="text-[11px] text-muted font-semibold mr-1">Draw TP/SL:</span>
            <button
              type="button"
              class="tfx-btn px-2.5 py-1 bg-profit/15 border border-profit/60 text-profit font-bold text-[11px]"
              @click="spawnManualRr('BUY')"
            >
              + Draw Long (BUY)
            </button>
            <button
              type="button"
              class="tfx-btn px-2.5 py-1 bg-loss/15 border border-loss/60 text-loss font-bold text-[11px]"
              @click="spawnManualRr('SELL')"
            >
              + Draw Short (SELL)
            </button>
            <button
              type="button"
              class="tfx-btn px-2.5 py-1 bg-surface text-secondary hover:text-primary font-semibold text-[11px] flex items-center gap-1"
              @click="resetRrBoxToPrediction"
            >
              <RotateCcw class="w-3 h-3" />
              <span>Reset ke Prediksi</span>
            </button>
          </div>
          <span class="text-[10px] text-muted">
            Tarik titik bulat (Hijau/Kuning/Merah/Kanan) di chart untuk geser TP/SL &amp; cek hit duluan.
          </span>
        </div>

        <!-- TradingView Lightweight Chart -->
        <ClientOnly>
          <ZoneAnalysisChart
            :series-key="`${currentSnapshot.canonical_symbol}:${currentSnapshot.timeframe}`"
            :timeframe="currentSnapshot.timeframe"
            :candles="currentSnapshot.candles_json"
            :zones="currentSnapshot.zones_json"
            :ema-series="currentSnapshot.ema_series_json"
            :ema-period="summary?.ema_period ?? 50"
            :open-trades="symbolOpenTrades"
            :entry-plan="entryPlan"
            :forecast="forecast"
            :rr-box="rrBox"
            :rr-outcome="rrOutcome"
            :bar-seconds="currentBarSeconds"
            :price-digits="currentSnapshot.price_digits"
            :point-size="Number(currentSnapshot.point_size)"
            :show-zones="showZones"
            :show-ema="showEma"
            :show-entry-plan="showEntryPlan"
            :show-forecast="showForecast"
            :show-rr-box="showRrBox"
            :show-orders="showOrders"
            :highlighted-zone-id="highlightedZoneId"
            :display-timezone="displayTimezone"
            @update:rr-box="handleRrBoxDrag"
          />
          <template #fallback>
            <div class="h-[430px] rounded-btn bg-elevated flex items-center justify-center text-xs text-muted">
              Memuat Interactive Candlestick Chart...
            </div>
          </template>
        </ClientOnly>

        <!-- Real-Time First-Hit TP vs SL Status Strip -->
        <div
          v-if="showRrBox && rrBox && rrOutcome"
          class="p-2.5 rounded-btn border text-xs tfx-num flex flex-wrap items-center justify-between gap-2"
          :class="
            rrOutcome.status === 'TP_HIT'
              ? 'border-profit bg-profit/10 text-profit'
              : rrOutcome.status === 'SL_HIT'
                ? 'border-loss bg-loss/10 text-loss'
                : rrOutcome.status === 'RUNNING'
                  ? 'border-accent bg-elevated text-primary'
                  : 'border-subtle bg-elevated text-secondary'
          "
        >
          <div class="flex flex-wrap items-center gap-2 font-bold">
            <span class="px-2 py-0.5 rounded-badge bg-canvas border border-current text-[11px]">
              <template v-if="rrOutcome.status === 'TP_HIT'">
                TP HIT DULUAN @ {{ rrOutcome.hitTime ? formatCheckpointTime(rrOutcome.hitTime) : '-' }} WIB (+{{ rrOutcome.rrRatio.toFixed(2) }}R)
              </template>
              <template v-else-if="rrOutcome.status === 'SL_HIT'">
                SL HIT DULUAN @ {{ rrOutcome.hitTime ? formatCheckpointTime(rrOutcome.hitTime) : '-' }} WIB (-1.00R)
              </template>
              <template v-else-if="rrOutcome.status === 'RUNNING'">
                RUNNING ({{ rrOutcome.currentR >= 0 ? '+' : '' }}{{ rrOutcome.currentR.toFixed(2) }}R)
              </template>
              <template v-else>
                MENUNGGU HARGA SENTUH ENTRY
              </template>
            </span>
            <span>{{ rrBox.side }} &middot; RR 1:{{ rrOutcome.rrRatio.toFixed(2) }}</span>
          </div>
          <div class="text-[11px] text-secondary">
            Entry <strong class="text-primary">{{ rrBox.entryPrice }}</strong>
            &middot; SL <strong class="text-loss">{{ rrBox.stopLoss }}</strong> (-{{ rrOutcome.slPoints }}pt)
            &middot; TP <strong class="text-profit">{{ rrBox.takeProfit }}</strong> (+{{ rrOutcome.tpPoints }}pt)
          </div>
        </div>

        <!-- Legend & Update Timestamp -->
        <div class="flex flex-wrap items-center justify-between gap-2 text-[11px] text-muted">
          <div class="flex flex-wrap items-center gap-3">
            <span class="inline-flex items-center gap-1.5">
              <span class="w-3 h-2.5 rounded-sm bg-profit/40 border border-profit inline-block" />
              <span>Zona Buy (Support / Demand / Bull FVG)</span>
            </span>
            <span class="inline-flex items-center gap-1.5">
              <span class="w-3 h-2.5 rounded-sm bg-loss/40 border border-loss inline-block" />
              <span>Zona Sell (Resistance / Supply / Bear FVG)</span>
            </span>
            <span class="inline-flex items-center gap-1.5">
              <span class="w-3 h-0.5 bg-accent inline-block" />
              <span>EMA {{ summary?.ema_period ?? 50 }} &amp; Entry</span>
            </span>
            <span class="inline-flex items-center gap-1.5">
              <span class="w-3 h-0.5 bg-purple-500 inline-block" />
              <span>Proyeksi Jalur &amp; Target Zona</span>
            </span>
          </div>
          <span class="tfx-num">Update: {{ formatUpdatedAt(currentSnapshot.updated_at) }} WIB</span>
        </div>
      </section>

      <!-- Right 4 Cols: Structured Analysis Verdict + Active Zones List -->
      <aside class="xl:col-span-4 space-y-4">
        <!-- Analysis Verdict Card -->
        <section v-if="summary" class="tfx-card p-4 space-y-3">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <h2 class="tfx-heading text-xs sm:text-sm font-bold flex items-center gap-1.5">
              <Activity class="w-4 h-4 text-accent shrink-0" />
              <span>Hasil Analisis Bot</span>
            </h2>
            <span
              class="px-2 py-0.5 rounded-badge border text-[11px] font-bold tfx-num flex items-center gap-1 whitespace-nowrap shrink-0"
              :class="biasBadgeClass"
            >
              <TrendingUp v-if="summary.htf_bias === 'BULL'" class="w-3 h-3" />
              <TrendingDown v-else-if="summary.htf_bias === 'BEAR'" class="w-3 h-3" />
              <span>HTF {{ summary.htf_bias }}</span>
            </span>
          </div>

          <div class="p-3 rounded-btn border text-xs space-y-1" :class="verdictBannerClass">
            <div class="font-bold">{{ summary.verdict_title }}</div>
            <p class="leading-relaxed opacity-90">{{ summary.verdict_detail }}</p>
          </div>

          <!-- 4 Guard Status Pills -->
          <div class="grid grid-cols-2 gap-2 text-xs tfx-num">
            <div class="p-2.5 rounded-btn bg-elevated border border-subtle">
              <div class="text-[10px] text-muted">EMA / BOS Bias</div>
              <div class="font-bold">{{ summary.ema_bias }} / {{ summary.bos_bias }}</div>
            </div>
            <div class="p-2.5 rounded-btn bg-elevated border border-subtle">
              <div class="text-[10px] text-muted">Spread Guard</div>
              <div class="font-bold" :class="summary.spread_ok ? 'text-profit' : 'text-loss'">
                {{ summary.spread_points }} / {{ summary.max_spread_points }} pt
              </div>
            </div>
            <div class="p-2.5 rounded-btn bg-elevated border border-subtle">
              <div class="text-[10px] text-muted">Sesi DST</div>
              <div class="font-bold truncate" :class="summary.session_ok ? 'text-profit' : 'text-warning'">
                {{ summary.session_ok ? 'AKTIF' : 'WAIT' }}
              </div>
            </div>
            <div class="p-2.5 rounded-btn bg-elevated border border-subtle">
              <div class="text-[10px] text-muted">USD News Filter</div>
              <div class="font-bold flex items-center gap-1" :class="summary.news_blocked ? 'text-loss' : 'text-profit'">
                <AlertTriangle v-if="summary.news_blocked" class="w-3 h-3" />
                <CheckCircle2 v-else class="w-3 h-3" />
                <span>{{ summary.news_blocked ? 'BLOCKED' : 'CLEAR' }}</span>
              </div>
            </div>
          </div>
        </section>

        <!-- Entry Analysis & 6-Factor Risk Score Card -->
        <section v-if="entryPlan" class="tfx-card p-4 space-y-3">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <h2 class="tfx-heading text-xs sm:text-sm font-bold flex items-center gap-1.5">
              <Crosshair class="w-4 h-4 text-accent shrink-0" />
              <span>Analisis Entry &amp; Skor</span>
            </h2>
            <span
              class="px-2.5 py-1 rounded-badge border text-[11px] font-bold tfx-num whitespace-nowrap shrink-0"
              :class="riskBadgeClass"
            >
              {{ entryPlan.grade_label }} &middot; {{ entryPlan.score }}/100
            </span>
          </div>

          <div class="flex items-center justify-between gap-2 text-xs tfx-num bg-elevated px-3 py-2 rounded-btn border border-subtle">
            <span
              class="font-bold"
              :class="entryPlan.side === 'BUY' ? 'text-profit' : 'text-loss'"
            >
              {{ entryPlan.scenario_label }}
            </span>
            <span class="text-muted truncate">{{ entryPlan.zone_label }}</span>
          </div>

          <!-- Entry / SL / TP Coordinates -->
          <div class="grid grid-cols-3 gap-2 text-xs tfx-num">
            <div class="p-2 rounded-btn bg-canvas border border-subtle">
              <div class="text-[10px] text-muted">Plan Entry</div>
              <div class="font-bold text-info">{{ entryPlan.entry_price }}</div>
            </div>
            <div class="p-2 rounded-btn bg-canvas border border-subtle">
              <div class="text-[10px] text-muted">Stop Loss</div>
              <div class="font-bold text-loss">{{ entryPlan.stop_loss }}</div>
            </div>
            <div class="p-2 rounded-btn bg-canvas border border-subtle">
              <div class="text-[10px] text-muted">TP (1:{{ entryPlan.rr_ratio }})</div>
              <div class="font-bold text-profit">{{ entryPlan.take_profit }}</div>
            </div>
          </div>

          <!-- Broker Real Sizing Preview -->
          <div class="grid grid-cols-3 gap-2 text-[11px] tfx-num bg-elevated p-2.5 rounded-btn border border-subtle">
            <div>
              <div class="text-[10px] text-muted">Est. Lot</div>
              <div class="font-bold text-primary">{{ entryPlan.est_lot }} lot</div>
            </div>
            <div>
              <div class="text-[10px] text-muted">Est. Risiko</div>
              <div class="font-bold text-loss">
                {{ entryPlan.est_risk_money !== null ? `-${entryPlan.est_risk_money.toLocaleString()}` : '-' }}
                <span v-if="entryPlan.est_risk_money !== null" class="text-[9px]">{{ entryPlan.currency }}</span>
              </div>
            </div>
            <div>
              <div class="text-[10px] text-muted">Est. Profit</div>
              <div class="font-bold text-profit">
                {{ entryPlan.est_reward_money !== null ? `+${entryPlan.est_reward_money.toLocaleString()}` : '-' }}
                <span v-if="entryPlan.est_reward_money !== null" class="text-[9px]">{{ entryPlan.currency }}</span>
              </div>
            </div>
          </div>

          <div
            v-if="entryPlan.lot_exceeds_risk_budget"
            class="p-2.5 rounded-btn border border-warning bg-canvas text-[11px] text-warning flex items-start gap-2"
          >
            <ShieldAlert class="w-4 h-4 shrink-0 mt-0.5" />
            <span>
              Lot minimum <strong>{{ entryPlan.est_lot }}</strong> pada jarak SL ini berisiko
              <strong>{{ entryPlan.risk_pct_actual }}%</strong> (melebihi budget <strong>{{ botConfig?.risk_per_trade_pct ?? 0.5 }}%</strong>).
              8-Gate Risk Guard akan menahan entry sampai jarak SL lebih ketat atau saldo lebih besar.
            </span>
          </div>

          <!-- 6-Factor Transparent Score Breakdown -->
          <div class="space-y-1.5 pt-1">
            <div class="text-[10px] font-semibold uppercase text-muted">Rincian 6 Faktor Risiko</div>
            <div
              v-for="fac in entryPlan.factors"
              :key="fac.code"
              class="flex items-center justify-between gap-2 text-[11px] bg-canvas px-2.5 py-1.5 rounded-btn border border-subtle"
            >
              <div class="min-w-0">
                <div class="font-semibold text-primary truncate">{{ fac.label }}</div>
                <div class="text-[10px] text-muted truncate">{{ fac.detail }}</div>
              </div>
              <span
                class="tfx-num font-bold shrink-0 px-1.5 py-0.5 rounded-badge text-[10px]"
                :class="
                  fac.status === 'PASS'
                    ? 'bg-profit/15 text-profit'
                    : fac.status === 'WARN'
                      ? 'bg-warning/15 text-warning'
                      : 'bg-loss/15 text-loss'
                "
              >
                {{ fac.score }}/{{ fac.max_score }}
              </span>
            </div>
          </div>
        </section>

        <!-- Probabilistic Path Forecast & Time Checkpoints Card -->
        <section v-if="forecast" class="tfx-card p-4 space-y-3">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <h2 class="tfx-heading text-xs sm:text-sm font-bold flex items-center gap-1.5">
              <Sparkles class="w-4 h-4 text-purple-400 shrink-0" />
              <span>Proyeksi Pola &amp; Waktu</span>
            </h2>
            <span class="px-2 py-0.5 rounded-badge border border-purple-500/60 bg-purple-500/15 text-purple-300 text-[11px] font-bold tfx-num whitespace-nowrap">
              {{ forecast.primary_side }} {{ forecast.primary_probability_pct }}%
            </span>
          </div>

          <!-- Primary vs Alternative Probability Bar -->
          <div class="space-y-1 text-[11px] tfx-num">
            <div class="flex justify-between">
              <span class="font-semibold text-primary">
                Skenario Utama ({{ forecast.primary_side }}): <strong>{{ forecast.primary_probability_pct }}%</strong>
              </span>
              <span class="text-muted">Alternatif BO: {{ forecast.alt_probability_pct }}%</span>
            </div>
            <div class="h-2 rounded-badge bg-elevated overflow-hidden flex border border-subtle">
              <div
                class="h-full bg-purple-500"
                :style="{ width: `${forecast.primary_probability_pct}%` }"
              />
            </div>
            <div class="flex justify-between text-[10px] text-muted">
              <span>KNN: {{ forecast.pattern_sample_count }} pola historis Exness</span>
              <span>Kemiripan: {{ forecast.pattern_similarity_pct }}%</span>
            </div>
          </div>

          <!-- Estimated WIB Time Checkpoints -->
          <div class="space-y-1.5">
            <div class="text-[10px] font-semibold uppercase text-muted flex items-center gap-1">
              <Clock class="w-3 h-3" />
              <span>Estimasi Checkpoint Harga &amp; Jam (WIB)</span>
            </div>
            <div
              v-for="(pt, idx) in forecast.primary_path"
              :key="idx"
              class="flex items-center justify-between gap-2 text-[11px] tfx-num bg-canvas px-2.5 py-1.5 rounded-btn border border-subtle"
            >
              <div class="min-w-0">
                <div class="font-bold text-primary">
                  {{ idx === 0 ? 'NOW ' : '~' }}{{ formatCheckpointTime(pt.time) }} WIB
                  <span class="text-purple-400 ml-1">{{ pt.value }}</span>
                </div>
                <div class="text-[10px] text-muted truncate">{{ pt.note }}</div>
              </div>
              <span class="text-[10px] px-1.5 py-0.5 rounded-badge bg-elevated text-secondary shrink-0">
                {{ pt.label }}
              </span>
            </div>
          </div>

          <p class="text-[10px] text-muted leading-relaxed">
            {{ forecast.disclaimer }}
          </p>
        </section>

        <!-- Active Strategy Zones List -->
        <section class="tfx-card p-4 space-y-3">
          <div class="flex items-center justify-between">
            <h2 class="tfx-heading text-sm font-bold flex items-center gap-1.5">
              <Layers class="w-4 h-4 text-accent" />
              <span>Zona Marking Aktif</span>
            </h2>
            <span class="text-[11px] text-muted tfx-num">
              {{ currentSnapshot.zones_json.length }} / {{ summary?.active_zones_total ?? 0 }} zona
            </span>
          </div>

          <p class="text-[11px] text-muted">
            Klik salah satu zona di bawah untuk menyorot kotak zonanya di chart.
          </p>

          <div v-if="currentSnapshot.zones_json.length === 0" class="p-4 rounded-btn bg-elevated text-center text-xs text-muted">
            Belum ada zona terkonfirmasi yang aktif untuk parameter saat ini.
          </div>

          <div v-else class="space-y-2 max-h-[300px] overflow-y-auto pr-1">
            <button
              v-for="z in currentSnapshot.zones_json"
              :key="z.id"
              type="button"
              class="w-full text-left p-2.5 rounded-btn border transition-colors text-xs tfx-num space-y-1"
              :class="
                highlightedZoneId === z.id
                  ? 'border-accent bg-elevated'
                  : 'border-subtle bg-canvas hover:bg-elevated'
              "
              @click="highlightedZoneId = highlightedZoneId === z.id ? null : z.id"
            >
              <div class="flex items-center justify-between gap-2">
                <span
                  class="font-bold px-1.5 py-0.5 rounded-badge text-[10px]"
                  :class="z.polarity === 'BULL' ? 'bg-profit/20 text-profit' : 'bg-loss/20 text-loss'"
                >
                  {{ z.label }}
                </span>
                <span class="text-[11px] text-secondary">
                  {{ z.distance_pts === 0 ? 'DI DALAM ZONA' : `Jarak ${z.distance_pts} pt` }}
                </span>
              </div>
              <div class="flex items-center justify-between text-[11px]">
                <span class="text-primary font-semibold">{{ z.low }} - {{ z.high }}</span>
                <span class="text-muted">
                  {{ z.used_count > 0 ? `Terpakai ${z.used_count}x` : 'Fresh' }}
                </span>
              </div>
            </button>
          </div>
        </section>
      </aside>
    </div>
  </div>
</template>
