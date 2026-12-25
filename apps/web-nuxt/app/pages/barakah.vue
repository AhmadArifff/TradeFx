<script setup lang="ts">
import {
  AlertTriangle,
  BookOpenCheck,
  ChevronDown,
  ChevronUp,
  Download,
  HeartHandshake,
  Plus,
} from 'lucide-vue-next'
import type { CharityBucket } from '~/types/database'

const { client, user } = useSupabase()
const {
  activeAccount,
  trades,
  profitConfig,
  charityBuckets,
  profitLedgers,
  disbursements,
  loadAccountDashboard,
  showToast,
  exportCsv,
} = useTradefxData()

const showDalilGuide = ref(false)
const disbModalOpen = ref(false)
const selectedBucket = ref<CharityBucket | null>(null)

const disbAmount = ref('')
const disbRecipient = ref('')
const disbChannel = ref('CASH')
const disbNotes = ref('')

const currency = computed(() => activeAccount.value?.account_currency || 'USD')
const isDemo = computed(() => activeAccount.value?.account_type === 'DEMO')

const closedTrades = computed(() => trades.value.filter((t) => t.status === 'CLOSED'))
const swapTradesCount = computed(() => closedTrades.value.filter((t) => Number(t.swap) !== 0).length)
const cumulativeNetPnl = computed(() =>
  Math.round(closedTrades.value.reduce((acc, t) => acc + Number(t.net_profit), 0) * 100) / 100,
)
const currentHwm = computed(() => Number(profitConfig.value?.profit_sharing_hwm || 0))
const allocatableProfit = computed(() => Math.max(0, Math.round((cumulativeNetPnl.value - currentHwm.value) * 100) / 100))
const ownerSharePreview = computed(() =>
  Math.round(allocatableProfit.value * (Number(profitConfig.value?.owner_share_pct ?? 50) / 100) * 100) / 100,
)
const charitySharePreview = computed(() => Math.round((allocatableProfit.value - ownerSharePreview.value) * 100) / 100)

const totalCharityLocked = computed(() =>
  profitLedgers.value.reduce((acc, l) => acc + Number(l.charity_share_amount), 0),
)
const totalDisbursed = computed(() =>
  disbursements.value.reduce((acc, d) => acc + Number(d.amount), 0),
)
const undisbursedBalance = computed(() => Math.max(0, Math.round((totalCharityLocked.value - totalDisbursed.value) * 100) / 100))

function bucketAmount(pct: number) {
  const base = charitySharePreview.value > 0 ? charitySharePreview.value : undisbursedBalance.value
  return Math.round(base * (pct / 100) * 100) / 100
}

function openDisburseModal(bucket: CharityBucket) {
  selectedBucket.value = bucket
  disbAmount.value = String(bucketAmount(bucket.allocation_pct) || '')
  disbRecipient.value = ''
  disbChannel.value = 'CASH'
  disbNotes.value = ''
  disbModalOpen.value = true
}

async function lockCurrentPeriod() {
  if (!activeAccount.value || !user.value) return
  if (allocatableProfit.value <= 0) {
    showToast('err', 'Belum ada Net Profit baru di atas High-Water Mark (HWM) untuk dibagi hasil.')
    return
  }
  const today = new Date().toISOString().slice(0, 10)
  const breakdown = charityBuckets.value.map((b) => ({
    code: b.code,
    name: b.name,
    pct: b.allocation_pct,
    amount: Math.round(charitySharePreview.value * (b.allocation_pct / 100) * 100) / 100,
  }))

  const { error } = await client.from('profit_sharing_ledgers').insert({
    account_id: activeAccount.value.id,
    owner_id: user.value.id,
    period_start: today,
    period_end: today,
    period_net_profit: allocatableProfit.value,
    cumulative_net_profit: cumulativeNetPnl.value,
    hwm_before: currentHwm.value,
    hwm_after: cumulativeNetPnl.value,
    allocatable_profit: allocatableProfit.value,
    owner_share_amount: ownerSharePreview.value,
    charity_share_amount: charitySharePreview.value,
    bucket_breakdown_json: breakdown,
    currency: currency.value,
    status: 'LOCKED',
  })
  if (error) {
    showToast('err', `Gagal mengunci periode: ${error.message}`)
    return
  }

  await client
    .from('profit_sharing_configs')
    .update({ profit_sharing_hwm: cumulativeNetPnl.value })
    .eq('account_id', activeAccount.value.id)

  showToast('ok', 'Periode Barakah 50/50 dikunci & HWM diperbarui!')
  await loadAccountDashboard()
}

async function submitDisbursement() {
  if (!activeAccount.value || !user.value || !selectedBucket.value) return
  const amt = Number(disbAmount.value)
  if (!Number.isFinite(amt) || amt <= 0) {
    showToast('err', 'Nominal penyaluran harus lebih besar dari 0.')
    return
  }
  const { error } = await client.from('charity_disbursements').insert({
    owner_id: user.value.id,
    account_id: activeAccount.value.id,
    bucket_id: selectedBucket.value.id,
    amount: amt,
    currency: currency.value,
    recipient_name: disbRecipient.value.trim() || 'Hamba Allah (Anonim)',
    channel: disbChannel.value,
    notes: disbNotes.value.trim() || null,
  })
  if (error) {
    showToast('err', `Gagal mencatat penyaluran: ${error.message}`)
    return
  }
  disbModalOpen.value = false
  showToast('ok', `Penyaluran ke pos ${selectedBucket.value.name} berhasil dicatat.`)
  await loadAccountDashboard()
}

function handleExportBarakah() {
  exportCsv(
    `tradefx-barakah-disbursements-${new Date().toISOString().slice(0, 10)}.csv`,
    disbursements.value.map((d) => {
      const bucket = charityBuckets.value.find((b) => b.id === d.bucket_id)
      return {
        disbursed_at: d.disbursed_at,
        bucket: bucket?.name || d.bucket_id,
        amount: d.amount,
        currency: d.currency,
        recipient: d.recipient_name,
        channel: d.channel || '',
        notes: d.notes || '',
      }
    }),
  )
}
</script>

<template>
  <div class="space-y-5">
    <!-- Header -->
    <div class="flex flex-wrap items-center justify-between gap-3">
      <div class="space-y-1">
        <div class="flex flex-wrap items-center gap-2">
          <h1 class="tfx-heading text-base font-bold">Barakah 50/50 Journal</h1>
          <span
            class="px-2.5 py-0.5 rounded-badge border text-[11px] font-bold"
            :class="isDemo ? 'border-info text-info' : 'border-barakah text-barakah'"
          >
            {{ isDemo ? 'MODE SIMULASI DEMO' : 'RIIL LIVE LEDGER' }}
          </span>
        </div>
        <p class="text-xs text-muted">
          Komitmen <strong>'Azam Sedekah 50/50 (Bukan Nazar)</strong> berbasis Net Realized Profit di atas High-Water Mark.
        </p>
      </div>
      <button
        type="button"
        class="tfx-btn px-4 py-2 bg-elevated text-xs font-semibold flex items-center gap-2"
        @click="handleExportBarakah"
      >
        <Download class="w-4 h-4" />
        <span>Export CSV</span>
      </button>
    </div>

    <!-- Swap Warning Banner (HR. Muslim 1015) -->
    <div
      v-if="swapTradesCount > 0"
      class="p-3.5 rounded-card border-2 border-warning bg-surface text-xs text-warning flex items-start gap-2.5"
    >
      <AlertTriangle class="w-4 h-4 shrink-0 mt-0.5" />
      <span>
        Terdeteksi {{ swapTradesCount }} trade dengan biaya swap tidak nol. Pastikan status <strong>Swap-Free</strong>
        broker aktif atau nyalakan <em>Auto-Close Before Swap</em> di menu Risk &amp; Rules (HR. Muslim 1015).
      </span>
    </div>

    <!-- 4 KPI Cards -->
    <div class="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3 sm:gap-4">
      <div class="tfx-card p-4 space-y-1">
        <div class="text-xs text-muted">Cumulative Net PnL</div>
        <div class="text-xl font-bold tfx-num" :class="cumulativeNetPnl >= 0 ? 'text-profit' : 'text-loss'">
          {{ cumulativeNetPnl >= 0 ? '+' : '' }}{{ cumulativeNetPnl.toLocaleString() }} {{ currency }}
        </div>
        <div class="text-[11px] text-muted tfx-num">HWM Saat Ini: {{ currentHwm.toLocaleString() }}</div>
      </div>

      <div class="tfx-card p-4 space-y-1">
        <div class="text-xs text-muted">Allocatable Profit (Di Atas HWM)</div>
        <div class="text-xl font-bold tfx-num text-barakah">
          {{ allocatableProfit.toLocaleString() }} {{ currency }}
        </div>
        <button
          type="button"
          class="text-[11px] font-bold text-accent underline"
          @click="lockCurrentPeriod"
        >
          Kunci Rekap Periode Ini
        </button>
      </div>

      <div class="tfx-card p-4 space-y-1">
        <div class="text-xs text-muted">Porsi Owner (50%) / Infaq (50%)</div>
        <div class="text-lg font-bold tfx-num">
          {{ ownerSharePreview.toLocaleString() }} / <span class="text-barakah">{{ charitySharePreview.toLocaleString() }}</span>
        </div>
        <div class="text-[11px] text-muted">Rugi ditutup dulu sebelum bagi hasil</div>
      </div>

      <div class="tfx-card p-4 space-y-1">
        <div class="text-xs text-muted">Saldo Infaq Siap Salur</div>
        <div class="text-xl font-bold tfx-num text-profit">
          {{ undisbursedBalance.toLocaleString() }} {{ currency }}
        </div>
        <div class="text-[11px] text-muted tfx-num">
          Sudah Disalurkan: {{ totalDisbursed.toLocaleString() }} {{ currency }}
        </div>
      </div>
    </div>

    <!-- 5 Pos Penyaluran (QS. Al-Baqarah: 215 & Hadits Shahih) -->
    <section class="tfx-card p-4 sm:p-5 space-y-4">
      <div class="flex items-center justify-between gap-2">
        <div class="flex items-center gap-2">
          <HeartHandshake class="w-5 h-5 text-barakah shrink-0" />
          <h2 class="tfx-heading text-sm font-bold">5 Pos Penyaluran (Dari Porsi 50% Infaq)</h2>
        </div>
        <span class="text-xs text-muted">Urutan QS. Al-Baqarah: 215</span>
      </div>

      <div class="grid grid-cols-1 md:grid-cols-2 gap-3">
        <div
          v-for="b in charityBuckets"
          :key="b.id"
          class="p-4 rounded-btn bg-elevated border border-subtle flex flex-col justify-between gap-3"
        >
          <div class="space-y-1">
            <div class="flex items-center justify-between gap-2">
              <span class="font-bold text-sm">
                {{ b.priority_order }}. {{ b.name }}
              </span>
              <span class="px-2 py-0.5 rounded-badge bg-surface border border-subtle text-xs font-bold tfx-num text-barakah">
                {{ b.allocation_pct }}%
              </span>
            </div>
            <p class="text-xs text-secondary">{{ b.description }}</p>
            <div class="text-[11px] text-muted font-medium">Dalil: {{ b.dalil_reference }}</div>
          </div>

          <div class="flex items-center justify-between pt-2 border-t border-subtle">
            <span class="tfx-num font-bold text-sm text-primary">
              Est. {{ bucketAmount(b.allocation_pct).toLocaleString() }} {{ currency }}
            </span>
            <button
              type="button"
              class="tfx-btn px-3 py-1.5 bg-surface text-xs font-semibold flex items-center gap-1.5"
              @click="openDisburseModal(b)"
            >
              <Plus class="w-3.5 h-3.5" />
              <span>Catat Salur</span>
            </button>
          </div>
        </div>
      </div>
    </section>

    <!-- Kartu Dalil & 3 Rambu Fikih (Expandable) -->
    <section class="tfx-card p-4 sm:p-5 space-y-3">
      <button
        type="button"
        class="w-full flex items-center justify-between text-left"
        @click="showDalilGuide = !showDalilGuide"
      >
        <div class="flex items-center gap-2">
          <BookOpenCheck class="w-5 h-5 text-accent shrink-0" />
          <span class="tfx-heading text-sm font-bold">Panduan Dalil Shahih &amp; 3 Rambu Fikih</span>
        </div>
        <ChevronUp v-if="showDalilGuide" class="w-5 h-5 text-muted" />
        <ChevronDown v-else class="w-5 h-5 text-muted" />
      </button>

      <div v-if="showDalilGuide" class="space-y-3 pt-2 border-t border-subtle text-xs sm:text-sm text-secondary leading-relaxed">
        <div class="space-y-1">
          <div class="font-bold text-primary">1. Jadikan 'Azam (Komitmen Niat), Bukan Nazar</div>
          <p>
            Semangat "bermitra dengan Allah" (seperti kisah Ir. Sholah Athiyah di Mesir) adalah motivasi spiritual
            (<em>tijaratan lan tabur</em>, QS. Fathir: 29). Hindari lafaz <em>nazar</em> agar tidak memberatkan saat drawdown atau darurat keluarga.
          </p>
        </div>
        <div class="space-y-1">
          <div class="font-bold text-primary">2. Kemurnian Sumber Harta (HR. Muslim 1015 &amp; Fatwa DSN-MUI No. 28/2002)</div>
          <p>
            "Allah Maha Baik (Thayyib) dan tidak menerima kecuali yang halal." Pastikan akun bebas bunga inap (<strong>Swap-Free</strong>)
            dan konsultasikan mekanisme transaksi margin/leverage langsung kepada ustadz/ahli fikih muamalah sebelum memakai dana asli.
          </p>
        </div>
        <div class="space-y-1">
          <div class="font-bold text-primary">3. Dalil Urutan Penyaluran</div>
          <ul class="list-disc pl-5 space-y-1">
            <li><strong>QS. Al-Baqarah: 215</strong> &amp; <strong>HR. Bukhari 1427, 1461</strong>: Prioritaskan orang tua &amp; kerabat dekat (2 pahala: sedekah &amp; silaturahim).</li>
            <li><strong>HR. Bukhari 5353</strong>: Membantu janda &amp; orang miskin setara pahala jihad / puasa siang &amp; shalat malam.</li>
            <li><strong>HR. Bukhari 5304</strong>: Pengasuh anak yatim sangat dekat dengan Rasulullah SAW di surga.</li>
            <li><strong>HR. Muslim 1631 &amp; 2588</strong>: Sedekah jariyah terus mengalir pahalanya, dan sedekah tidak mengurangi harta.</li>
          </ul>
        </div>
      </div>
    </section>

    <!-- Riwayat Penyaluran -->
    <section class="tfx-card p-4 sm:p-5 space-y-3">
      <h2 class="tfx-heading text-sm font-bold">Riwayat Penyaluran Infaq</h2>
      <div v-if="disbursements.length === 0" class="text-xs text-muted p-4 bg-elevated rounded-btn text-center">
        Belum ada catatan penyaluran. Klik "Catat Salur" pada salah satu pos di atas saat dana disalurkan.
      </div>
      <div v-else class="space-y-2">
        <div
          v-for="d in disbursements"
          :key="d.id"
          class="p-3 rounded-btn bg-elevated border border-subtle flex flex-wrap items-center justify-between gap-2 text-xs tfx-num"
        >
          <div>
            <div class="font-bold">{{ d.recipient_name }} &middot; {{ d.channel || 'CASH' }}</div>
            <div class="text-muted">{{ new Date(d.disbursed_at).toLocaleString('id-ID') }} {{ d.notes ? `| ${d.notes}` : '' }}</div>
          </div>
          <div class="font-bold text-profit text-sm">{{ Number(d.amount).toLocaleString() }} {{ d.currency }}</div>
        </div>
      </div>
    </section>

    <!-- Modal Catat Penyaluran -->
    <div
      v-if="disbModalOpen && selectedBucket"
      class="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4"
      role="dialog"
      aria-modal="true"
    >
      <div class="tfx-card max-w-md w-full p-5 sm:p-6 space-y-4">
        <h3 class="tfx-heading text-sm font-bold">Catat Penyaluran: {{ selectedBucket.name }}</h3>
        <div class="space-y-3 text-xs">
          <div>
            <label class="block text-muted mb-1">Nominal ({{ currency }})</label>
            <input v-model="disbAmount" type="number" step="0.01" class="tfx-input w-full px-3 py-2 tfx-num" />
          </div>
          <div>
            <label class="block text-muted mb-1">Penerima / Lembaga (boleh anonim demi adab)</label>
            <input v-model="disbRecipient" type="text" placeholder="Hamba Allah / Panti Asuhan ..." class="tfx-input w-full px-3 py-2" />
          </div>
          <div>
            <label class="block text-muted mb-1">Kanal Penyaluran</label>
            <select v-model="disbChannel" class="tfx-input w-full px-3 py-2">
              <option value="CASH">Tunai Langsung (Cash)</option>
              <option value="BANK_TRANSFER">Transfer Bank / QRIS</option>
              <option value="LAZ_RESMI">LAZ / Lembaga Amil Resmi</option>
            </select>
          </div>
          <div>
            <label class="block text-muted mb-1">Catatan (opsional)</label>
            <input v-model="disbNotes" type="text" placeholder="Sembako / santunan bulanan..." class="tfx-input w-full px-3 py-2" />
          </div>
        </div>
        <div class="flex justify-end gap-2 pt-2">
          <button type="button" class="tfx-btn px-4 py-2 bg-elevated text-xs" @click="disbModalOpen = false">Batal</button>
          <button type="button" class="tfx-btn px-4 py-2 bg-profit text-white font-bold text-xs" @click="submitDisbursement">
            Simpan Catatan
          </button>
        </div>
      </div>
    </div>
  </div>
</template>
