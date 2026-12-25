<script setup lang="ts">
import {
  AlertOctagon,
  AlertTriangle,
  Pause,
  Play,
  Radar,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  Wifi,
  WifiOff,
} from 'lucide-vue-next'

const { statusLabel } = useTheme()
const {
  accounts,
  activeAccount,
  heartbeat,
  botConfig,
  symbolRules,
  trades,
  commands,
  equityCurve,
  loading,
  loadEquityCurve,
  sendCommand,
  quickSetupExnessDemo,
} = useTradefxData()

const panicModalOpen = ref(false)
const panicModalMode = ref<'BOT_ONLY' | 'ALL_INCLUDING_MANUAL'>('BOT_ONLY')

const connectionStatus = computed(() => heartbeat.value?.connection_status || 'NEVER_CONNECTED')
const openTrades = computed(() => trades.value.filter((t) => t.status === 'OPEN'))
const closedTrades = computed(() => trades.value.filter((t) => t.status === 'CLOSED'))

const winRatePct = computed(() => {
  if (closedTrades.value.length === 0) return 0
  const wins = closedTrades.value.filter((t) => Number(t.net_profit) > 0).length
  return Math.round((wins / closedTrades.value.length) * 1000) / 10
})

const currency = computed(() => activeAccount.value?.account_currency || 'USD')
const displayEquity = computed(() =>
  heartbeat.value ? Number(heartbeat.value.equity) : Number(activeAccount.value?.initial_balance || 0),
)
const displayDailyPnl = computed(() => (heartbeat.value ? Number(heartbeat.value.daily_pnl) : 0))

const statusBadgeColor = computed(() => {
  if (connectionStatus.value === 'OFFLINE') return 'border-loss text-loss'
  if (connectionStatus.value === 'DEGRADED') return 'border-warning text-warning'
  if (connectionStatus.value === 'NEVER_CONNECTED') return 'border-subtle text-muted'
  if (heartbeat.value?.bot_state === 'CIRCUIT_BREAKER_TRIPPED') return 'border-loss text-loss'
  if (heartbeat.value?.bot_state === 'RUNNING') return 'border-profit text-profit'
  return 'border-warning text-warning'
})

function openPanic(mode: 'BOT_ONLY' | 'ALL_INCLUDING_MANUAL') {
  panicModalMode.value = mode
  panicModalOpen.value = true
}

async function confirmPanic() {
  panicModalOpen.value = false
  const cmd = panicModalMode.value === 'BOT_ONLY' ? 'PANIC_CLOSE_BOT' : 'PANIC_CLOSE_ALL'
  await sendCommand(cmd, {}, 60)
}
</script>

<template>
  <div class="space-y-5">
    <!-- Empty State: 1-Click Exness Demo + Barakah 50/50 Onboarding -->
    <div v-if="!loading && accounts.length === 0" class="tfx-card p-6 sm:p-8 max-w-2xl mx-auto text-center space-y-4">
      <div class="mx-auto w-12 h-12 rounded-btn bg-elevated border border-subtle flex items-center justify-center text-accent">
        <ShieldCheck class="w-6 h-6" />
      </div>
      <h1 class="tfx-heading text-base font-bold">Selamat Datang di TradeFX Cockpit</h1>
      <p class="text-xs sm:text-sm text-secondary max-w-lg mx-auto">
        Belum ada akun MT5 yang terdaftar di akun Supabase kamu. Klik tombol di bawah untuk membuat profil
        <strong>Exness Demo #416738842</strong>, 8-Gate Risk Guard, aturan sesi XAUUSDm &amp; BTCUSDm, serta
        <strong>5 Pos Barakah 50/50 (QS. Al-Baqarah: 215)</strong> secara otomatis.
      </p>
      <button
        type="button"
        class="tfx-btn px-5 py-2.5 bg-accent text-accent-fg font-bold text-sm"
        @click="quickSetupExnessDemo"
      >
        Setup Cepat Exness Demo + 5 Pos Barakah
      </button>
    </div>

    <template v-else-if="activeAccount">
      <!-- Top Status Strip -->
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div class="space-y-0.5">
          <h1 class="tfx-heading text-base font-bold">{{ activeAccount.label }}</h1>
          <p class="text-xs text-muted tfx-num">
            MT5 #{{ activeAccount.mt5_login }} &middot; {{ activeAccount.mt5_server }} &middot; Magic #{{ activeAccount.magic_number }}
          </p>
        </div>

        <div class="flex flex-wrap items-center gap-2">
          <span
            class="px-3 py-1.5 rounded-badge border bg-surface text-xs font-bold flex items-center gap-1.5 tfx-num"
            :class="statusBadgeColor"
          >
            <Wifi v-if="connectionStatus === 'ONLINE'" class="w-3.5 h-3.5" />
            <WifiOff v-else class="w-3.5 h-3.5" />
            <span>
              {{ statusLabel(heartbeat?.bot_state || connectionStatus) }}
              <template v-if="heartbeat"> ({{ heartbeat.staleness_seconds }}s)</template>
            </span>
          </span>
          <span
            class="px-3 py-1.5 rounded-badge border bg-surface text-xs font-semibold"
            :class="activeAccount.account_type === 'DEMO' ? 'border-info text-info' : 'border-profit text-profit'"
          >
            {{ activeAccount.account_type }}
          </span>
        </div>
      </div>

      <!-- Critical Guard Banners -->
      <div
        v-if="heartbeat && !heartbeat.algo_trading_allowed"
        class="p-3.5 rounded-card border-2 border-loss bg-surface text-xs sm:text-sm text-loss flex items-center gap-3 font-semibold"
        role="alert"
      >
        <ShieldAlert class="w-5 h-5 shrink-0" />
        <span>ALGO TRADING DISABLED DI MT5! Bot tidak dapat mengirim order (retcode 10027). Aktifkan tombol Algo Trading di MT5.</span>
      </div>

      <div
        v-if="botConfig?.circuit_breaker_tripped"
        class="p-3.5 rounded-card border-2 border-warning bg-surface text-xs sm:text-sm text-warning flex flex-wrap items-center justify-between gap-3 font-semibold"
        role="alert"
      >
        <div class="flex items-center gap-2.5">
          <AlertTriangle class="w-5 h-5 shrink-0" />
          <span>CIRCUIT BREAKER AKTIF: {{ botConfig.circuit_breaker_reason || 'Batas Drawdown Tercapai' }}</span>
        </div>
        <button
          type="button"
          class="tfx-btn px-3 py-1.5 bg-elevated text-xs text-primary flex items-center gap-1.5"
          @click="sendCommand('RESET_CB', {}, 120)"
        >
          <RotateCcw class="w-3.5 h-3.5" />
          <span>Kirim RESET_CB</span>
        </button>
      </div>

      <!-- 4 KPI Cards (2x2 on mobile, 4-col on desktop) -->
      <div class="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3 sm:gap-4">
        <div class="tfx-card p-4 space-y-1">
          <div class="text-xs text-muted">Equity ({{ currency }})</div>
          <div class="text-xl sm:text-2xl font-bold tfx-num">
            {{ displayEquity.toLocaleString() }}
          </div>
          <div class="text-[11px] text-muted tfx-num">
            Balance: {{ (heartbeat ? Number(heartbeat.balance) : Number(activeAccount.initial_balance)).toLocaleString() }}
          </div>
        </div>

        <div class="tfx-card p-4 space-y-1">
          <div class="text-xs text-muted">Daily Net PnL (incl. swap+comm)</div>
          <div
            class="text-xl sm:text-2xl font-bold tfx-num"
            :class="displayDailyPnl >= 0 ? 'text-profit' : 'text-loss'"
          >
            {{ displayDailyPnl >= 0 ? '+' : '' }}{{ displayDailyPnl.toLocaleString() }}
          </div>
          <div class="text-[11px] text-muted tfx-num">
            Floating: {{ (heartbeat ? Number(heartbeat.floating_pnl) : 0).toLocaleString() }} {{ currency }}
          </div>
        </div>

        <div class="tfx-card p-4">
          <DdBudgetMeter
            :used-pct="heartbeat ? Number(heartbeat.daily_dd_used_pct) : 0"
            :limit-pct="Number(botConfig?.max_daily_loss_pct || 3)"
            :soft-pause-pct="Number(botConfig?.daily_dd_soft_pause_pct || 2.2)"
            :hard-close-pct="Number(botConfig?.daily_dd_hard_close_pct || 2.7)"
            :reset-tz="activeAccount.daily_reset_tz"
          />
        </div>

        <div class="tfx-card p-4 space-y-1">
          <div class="text-xs text-muted">Open Positions &amp; Win Rate</div>
          <div class="text-xl sm:text-2xl font-bold tfx-num">
            {{ openTrades.length }} Open / {{ winRatePct }}%
          </div>
          <div class="text-[11px] text-muted tfx-num">
            Total Closed: {{ closedTrades.length }} &middot; Strategy: {{ botConfig?.strategy_code || 'SNR_MULTI_TF_V1' }}
          </div>
        </div>
      </div>

      <!-- Controls + Session/Spread Guard -->
      <div class="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <!-- Bot Control Panel -->
        <section class="tfx-card p-4 sm:p-5 lg:col-span-7 space-y-4">
          <div class="flex items-center justify-between">
            <h2 class="tfx-heading text-sm font-bold">Bot Control Panel</h2>
            <span class="text-xs text-muted tfx-num">
              Risk {{ botConfig?.risk_per_trade_pct ?? 0.5 }}%/trade &middot; Min RR 1:{{ botConfig?.min_rr_ratio ?? 2 }}
            </span>
          </div>

          <div class="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
            <button
              type="button"
              class="tfx-btn px-3 py-2 bg-profit text-white font-bold text-xs flex items-center justify-center gap-1.5"
              @click="sendCommand('START', {}, 120)"
            >
              <Play class="w-4 h-4" />
              <span>START</span>
            </button>

            <button
              type="button"
              class="tfx-btn px-3 py-2 bg-warning text-accent-fg font-bold text-xs flex items-center justify-center gap-1.5"
              @click="sendCommand('PAUSE', {}, 120)"
            >
              <Pause class="w-4 h-4" />
              <span>PAUSE</span>
            </button>

            <button
              type="button"
              class="tfx-btn px-3 py-2 bg-elevated text-primary font-semibold text-xs flex items-center justify-center gap-1.5"
              @click="sendCommand('SYNC_NOW', {}, 60)"
            >
              <RefreshCw class="w-4 h-4" />
              <span>SYNC</span>
            </button>

            <button
              type="button"
              class="tfx-btn px-3 py-2 bg-loss text-white font-bold text-xs flex items-center justify-center gap-1.5"
              @click="openPanic('BOT_ONLY')"
            >
              <AlertOctagon class="w-4 h-4" />
              <span>PANIC BOT</span>
            </button>
          </div>

          <div class="flex flex-wrap items-center justify-between gap-2 pt-1 border-t border-subtle">
            <span class="text-xs text-muted">
              Butuh tutup termasuk posisi manual MT5?
            </span>
            <button
              type="button"
              class="text-xs font-bold text-loss underline py-1 min-h-[36px]"
              @click="openPanic('ALL_INCLUDING_MANUAL')"
            >
              Emergency Close All (2-Step)
            </button>
          </div>

          <!-- Latest Command Lifecycle -->
          <div v-if="commands.length > 0" class="space-y-1.5 pt-1">
            <div class="text-[11px] font-semibold text-muted uppercase">Command Bus Terakhir</div>
            <div
              v-for="cmd in commands.slice(0, 3)"
              :key="cmd.id"
              class="flex items-center justify-between gap-2 text-xs bg-elevated px-3 py-2 rounded-btn"
            >
              <span class="tfx-num font-semibold">{{ cmd.command_type }}</span>
              <span
                class="tfx-num text-[11px] font-bold px-2 py-0.5 rounded-badge border"
                :class="
                  cmd.status === 'EXECUTED'
                    ? 'border-profit text-profit'
                    : cmd.status === 'PARTIAL_FAILED' || cmd.status === 'FAILED' || cmd.status === 'EXPIRED'
                      ? 'border-loss text-loss'
                      : 'border-warning text-warning'
                "
              >
                {{ cmd.status }}
              </span>
            </div>
          </div>
        </section>

        <!-- Session, Spread & Swap Guard + Decision Radar -->
        <section class="tfx-card p-4 sm:p-5 lg:col-span-5 space-y-4">
          <div class="flex items-center justify-between">
            <h2 class="tfx-heading text-sm font-bold">Session &amp; Decision Radar</h2>
            <Radar class="w-4 h-4 text-accent" />
          </div>

          <div class="space-y-2">
            <div
              v-for="rule in symbolRules"
              :key="rule.id"
              class="p-3 rounded-btn bg-elevated border border-subtle flex flex-wrap items-center justify-between gap-2 text-xs"
            >
              <div>
                <div class="font-bold tfx-num">
                  {{ rule.canonical_symbol }}
                  <span class="text-muted font-normal">({{ rule.broker_symbol }})</span>
                </div>
                <div class="text-[11px] text-secondary">
                  {{ rule.trade_24_7 ? '24/7 Crypto' : 'London + NY (DST)' }}
                  <template v-if="rule.auto_close_before_swap">
                    &middot; Auto-Close Swap {{ rule.swap_close_utc_hhmm }} UTC
                  </template>
                </div>
              </div>
              <div class="text-right tfx-num">
                <div class="font-semibold">
                  Sp: {{ heartbeat?.live_spreads?.[rule.canonical_symbol] ?? '--' }} / {{ rule.max_spread_points }}pt
                </div>
                <div class="text-[11px]" :class="rule.is_enabled ? 'text-profit' : 'text-muted'">
                  {{ rule.is_enabled ? 'ENABLED' : 'OFF' }}
                </div>
              </div>
            </div>
          </div>

          <!-- Decision Radar Feed -->
          <div class="space-y-1.5">
            <div class="text-[11px] font-semibold text-muted uppercase">Evaluasi Sinyal Terakhir</div>
            <div v-if="heartbeat?.last_eval_summary?.length" class="space-y-1">
              <div
                v-for="(ev, idx) in heartbeat.last_eval_summary.slice(0, 4)"
                :key="idx"
                class="text-xs bg-canvas px-2.5 py-1.5 rounded-btn border border-subtle flex items-center justify-between gap-2 tfx-num"
              >
                <span class="font-semibold">{{ ev.symbol }}</span>
                <span class="text-secondary truncate">{{ ev.decision }}: {{ ev.reason }}</span>
              </div>
            </div>
            <p v-else class="text-xs text-muted">
              Menunggu evaluasi candle M15 dari Python Bot Engine.
            </p>
          </div>
        </section>
      </div>

      <!-- Equity Curve -->
      <EquityChartSvg
        :points="equityCurve"
        :currency="currency"
        @change-range="loadEquityCurve"
      />

      <!-- Open Positions (Responsive Table -> Stacked Cards < 640px) -->
      <section class="tfx-card p-4 sm:p-5 space-y-3">
        <div class="flex items-center justify-between">
          <h2 class="tfx-heading text-sm font-bold">Open Positions</h2>
          <span class="text-xs text-muted tfx-num">{{ openTrades.length }} aktif</span>
        </div>

        <div v-if="openTrades.length === 0" class="p-4 rounded-btn bg-elevated text-center text-xs text-muted">
          Tidak ada posisi terbuka saat ini.
        </div>

        <div v-else class="space-y-2.5">
          <div
            v-for="pos in openTrades"
            :key="pos.id"
            class="p-3 rounded-btn bg-elevated border border-subtle flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs tfx-num"
          >
            <div class="space-y-1">
              <div class="flex items-center gap-2">
                <span
                  class="px-2 py-0.5 rounded-badge font-bold"
                  :class="pos.side === 'BUY' ? 'bg-profit text-white' : 'bg-loss text-white'"
                >
                  {{ pos.side }}
                </span>
                <span class="font-bold text-sm">{{ pos.canonical_symbol }}</span>
                <span class="text-muted">{{ pos.filled_volume }} lot &middot; #{{ pos.mt5_position_id }}</span>
              </div>
              <div class="text-secondary">
                Entry {{ pos.open_price }} &middot; SL {{ pos.stop_loss ?? '-' }} &middot; TP {{ pos.take_profit ?? '-' }}
              </div>
            </div>

            <div class="flex items-center justify-between sm:justify-end gap-3">
              <span
                class="font-bold text-sm"
                :class="Number(pos.net_profit) >= 0 ? 'text-profit' : 'text-loss'"
              >
                {{ Number(pos.net_profit) >= 0 ? '+' : '' }}{{ Number(pos.net_profit).toLocaleString() }} {{ currency }}
              </span>
              <button
                type="button"
                class="tfx-btn px-3 py-1.5 bg-surface text-loss text-xs font-bold"
                @click="sendCommand('CLOSE_TICKET', { mt5_position_id: pos.mt5_position_id }, 60)"
              >
                Close
              </button>
            </div>
          </div>
        </div>
      </section>
    </template>

    <PanicCloseModal
      :open="panicModalOpen"
      :mode="panicModalMode"
      :connection-status="connectionStatus"
      :open-positions-count="openTrades.length"
      :magic-number="activeAccount?.magic_number || 8801"
      @close="panicModalOpen = false"
      @confirm="confirmPanic"
    />
  </div>
</template>
