<script setup lang="ts">
import { AlertTriangle, CheckCircle2, Download } from 'lucide-vue-next'

const { activeAccount, trades, displayTimezone, exportCsv } = useTradefxData()

const filterSymbol = ref('ALL')
const filterStatus = ref('ALL')

const filteredTrades = computed(() =>
  trades.value.filter((t) => {
    if (filterSymbol.value !== 'ALL' && t.canonical_symbol !== filterSymbol.value) return false
    if (filterStatus.value !== 'ALL' && t.status !== filterStatus.value) return false
    return true
  }),
)

const currency = computed(() => activeAccount.value?.account_currency || 'USD')

function formatTime(iso: string | null) {
  if (!iso) return '-'
  try {
    return new Intl.DateTimeFormat('id-ID', {
      timeZone: displayTimezone.value,
      dateStyle: 'short',
      timeStyle: 'short',
    }).format(new Date(iso))
  } catch {
    return iso
  }
}

function handleExport() {
  exportCsv(
    `tradefx-journal-${new Date().toISOString().slice(0, 10)}.csv`,
    filteredTrades.value.map((t) => ({
      position_id: t.mt5_position_id,
      symbol: t.canonical_symbol,
      side: t.side,
      volume: t.filled_volume,
      open_price: t.open_price,
      close_price: t.close_price ?? '',
      swap: t.swap,
      commission: t.commission,
      net_profit: t.net_profit,
      status: t.status,
      close_reason: t.close_reason ?? '',
      session: t.session_tag ?? '',
      opened_at: t.opened_at,
      closed_at: t.closed_at ?? '',
    })),
  )
}
</script>

<template>
  <div class="space-y-5">
    <div class="flex flex-wrap items-center justify-between gap-3">
      <div>
        <h1 class="tfx-heading text-base font-bold">Trade Journal</h1>
        <p class="text-xs text-muted">
          Zona waktu tampilan: <span class="tfx-num text-primary">{{ displayTimezone }}</span> &middot; Audit Swap-Free otomatis
        </p>
      </div>
      <button
        type="button"
        class="tfx-btn px-4 py-2 bg-elevated text-xs font-semibold flex items-center gap-2"
        @click="handleExport"
      >
        <Download class="w-4 h-4" />
        <span>Export CSV</span>
      </button>
    </div>

    <!-- Filters -->
    <div class="tfx-card p-3 sm:p-4 flex flex-wrap items-center gap-3">
      <select v-model="filterSymbol" aria-label="Filter Simbol" class="tfx-input px-3 py-1.5 text-xs">
        <option value="ALL">Semua Simbol</option>
        <option value="XAUUSD">XAUUSD</option>
        <option value="BTCUSD">BTCUSD</option>
      </select>
      <select v-model="filterStatus" aria-label="Filter Status" class="tfx-input px-3 py-1.5 text-xs">
        <option value="ALL">Semua Status</option>
        <option value="OPEN">OPEN</option>
        <option value="CLOSED">CLOSED</option>
      </select>
      <span class="text-xs text-muted ml-auto tfx-num">{{ filteredTrades.length }} transaksi</span>
    </div>

    <div v-if="filteredTrades.length === 0" class="tfx-card p-8 text-center space-y-2">
      <p class="text-sm font-semibold text-secondary">Belum ada riwayat transaksi</p>
      <p class="text-xs text-muted">
        Transaksi yang dieksekusi oleh Python Bot Engine akan muncul otomatis di sini beserta status Swap-Free.
      </p>
    </div>

    <!-- Responsive Stacked Cards (mobile) / Clean Rows (desktop) -->
    <div v-else class="space-y-2.5">
      <div
        v-for="t in filteredTrades"
        :key="t.id"
        class="tfx-card p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs tfx-num"
      >
        <div class="space-y-1">
          <div class="flex flex-wrap items-center gap-2">
            <span
              class="px-2 py-0.5 rounded-badge font-bold"
              :class="t.side === 'BUY' ? 'bg-profit text-white' : 'bg-loss text-white'"
            >
              {{ t.side }}
            </span>
            <span class="font-bold text-sm">{{ t.canonical_symbol }}</span>
            <span class="text-muted">{{ t.filled_volume }} lot &middot; {{ t.status }}</span>
            <span
              v-if="t.signal_metadata?.risk_grade_label"
              class="px-2 py-0.5 rounded-badge border text-[10px] font-bold"
              :class="
                t.signal_metadata.risk_grade === 'LOW_RISK'
                  ? 'border-profit text-profit bg-profit/10'
                  : t.signal_metadata.risk_grade === 'MEDIUM_RISK'
                    ? 'border-warning text-warning bg-warning/10'
                    : 'border-loss text-loss bg-loss/10'
              "
            >
              {{ t.signal_metadata.risk_grade_label }} ({{ t.signal_metadata.risk_score }})
            </span>
            <span
              v-if="Number(t.swap) === 0"
              class="inline-flex items-center gap-1 text-[11px] text-profit"
            >
              <CheckCircle2 class="w-3.5 h-3.5" /> Swap-Free
            </span>
            <span
              v-else
              class="inline-flex items-center gap-1 text-[11px] text-warning font-semibold"
            >
              <AlertTriangle class="w-3.5 h-3.5" /> Swap {{ t.swap }}
            </span>
          </div>
          <div class="text-secondary">
            {{ formatTime(t.opened_at) }} &rarr; {{ formatTime(t.closed_at) }}
            <template v-if="t.close_reason"> &middot; {{ t.close_reason }}</template>
          </div>
        </div>

        <div class="text-left sm:text-right">
          <div
            class="text-base font-bold"
            :class="Number(t.net_profit) >= 0 ? 'text-profit' : 'text-loss'"
          >
            {{ Number(t.net_profit) >= 0 ? '+' : '' }}{{ Number(t.net_profit).toLocaleString() }} {{ currency }}
          </div>
          <div class="text-[11px] text-muted">
            Open {{ t.open_price }} &rarr; Close {{ t.close_price ?? '-' }}
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
