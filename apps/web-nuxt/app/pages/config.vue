<script setup lang="ts">
import { Save } from 'lucide-vue-next'

const { client } = useSupabase()
const {
  activeAccount,
  botConfig,
  symbolRules,
  loadAccountDashboard,
  sendCommand,
  showToast,
} = useTradefxData()

interface StrategyCatalogItem {
  code: string
  name: string
  description: string
  default_params: Record<string, unknown>
  is_enabled: boolean
}

const saving = ref(false)
const strategies = ref<StrategyCatalogItem[]>([])
const form = reactive({
  strategy_code: 'SMC_V1',
  auto_be_rr: 1.0,
  sizing_mode: 'RISK_PERCENT' as 'RISK_PERCENT' | 'FIXED_LOT',
  risk_per_trade_pct: 0.5,
  fixed_lot_size: 0.01,
  daily_dd_soft_pause_pct: 2.2,
  daily_dd_hard_close_pct: 2.7,
  max_daily_loss_pct: 3.0,
  max_overall_dd_pct: 8.0,
  max_open_positions: 2,
  max_positions_per_symbol: 1,
  min_rr_ratio: 2.0,
  max_margin_usage_pct: 50.0,
  min_margin_level_pct: 300.0,
})

onMounted(async () => {
  const { data } = await client
    .from('strategy_catalog')
    .select('code, name, description, default_params, is_enabled')
    .eq('is_enabled', true)
    .order('code')
  strategies.value = (data as StrategyCatalogItem[]) || []
})

watch(
  botConfig,
  (cfg) => {
    if (!cfg) return
    form.strategy_code = cfg.strategy_code
    form.auto_be_rr = Number((cfg.strategy_params as Record<string, unknown>)?.auto_be_rr ?? 0)
    form.sizing_mode = cfg.sizing_mode
    form.risk_per_trade_pct = Number(cfg.risk_per_trade_pct)
    form.fixed_lot_size = Number(cfg.fixed_lot_size)
    form.daily_dd_soft_pause_pct = Number(cfg.daily_dd_soft_pause_pct)
    form.daily_dd_hard_close_pct = Number(cfg.daily_dd_hard_close_pct)
    form.max_daily_loss_pct = Number(cfg.max_daily_loss_pct)
    form.max_overall_dd_pct = Number(cfg.max_overall_dd_pct)
    form.max_open_positions = Number(cfg.max_open_positions)
    form.max_positions_per_symbol = Number(cfg.max_positions_per_symbol)
    form.min_rr_ratio = Number(cfg.min_rr_ratio)
    form.max_margin_usage_pct = Number(cfg.max_margin_usage_pct)
    form.min_margin_level_pct = Number(cfg.min_margin_level_pct)
  },
  { immediate: true },
)

async function saveRiskConfig() {
  if (!botConfig.value || !activeAccount.value) return
  saving.value = true
  try {
    const selectedCatalog = strategies.value.find((s) => s.code === form.strategy_code)
    const baseParams =
      form.strategy_code !== botConfig.value.strategy_code && selectedCatalog
        ? { ...selectedCatalog.default_params }
        : { ...(botConfig.value.strategy_params || {}) }
    if (form.auto_be_rr > 0) {
      baseParams.auto_be_rr = form.auto_be_rr
    } else {
      delete baseParams.auto_be_rr
    }

    const { auto_be_rr: _ignore, ...riskFields } = form
    const { error } = await client
      .from('bot_configs')
      .update({ ...riskFields, strategy_params: baseParams })
      .eq('id', botConfig.value.id)
    if (error) {
      showToast('err', `Validasi DB menolak config: ${error.message}`)
      return
    }
    await sendCommand('RELOAD_CONFIG', {}, 120)
    await loadAccountDashboard()
    showToast('ok', 'Strategi & 8-Gate Risk disimpan + perintah RELOAD_CONFIG dikirim.')
  } finally {
    saving.value = false
  }
}

async function saveSymbolRule(ruleId: string, patch: Record<string, unknown>) {
  const { error } = await client.from('symbol_session_rules').update(patch).eq('id', ruleId)
  if (error) {
    showToast('err', `Gagal update simbol: ${error.message}`)
    return
  }
  await sendCommand('RELOAD_CONFIG', {}, 120)
  await loadAccountDashboard()
  showToast('ok', 'Aturan sesi & swap-free simbol diperbarui.')
}
</script>

<template>
  <div class="space-y-5">
    <div>
      <h1 class="tfx-heading text-base font-bold">Risk &amp; Session Rules</h1>
      <p class="text-xs text-muted">
        Zero Hardcode: seluruh perubahan langsung tersimpan di Supabase &amp; dibaca ulang oleh Python Bot Engine.
      </p>
    </div>

    <!-- 8-Gate Risk Form -->
    <form v-if="botConfig" class="tfx-card p-4 sm:p-6 space-y-4" @submit.prevent="saveRiskConfig">
      <h2 class="tfx-heading text-sm font-bold">8-Gate Prop-Firm Friendly Risk Guard</h2>

      <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4 text-xs">
        <div class="sm:col-span-2">
          <label class="block text-muted mb-1">Strategi Aktif (Dinamis dari strategy_catalog)</label>
          <select v-model="form.strategy_code" class="tfx-input w-full px-3 py-2">
            <option v-for="s in strategies" :key="s.code" :value="s.code">
              {{ s.code }} - {{ s.name }}
            </option>
          </select>
        </div>
        <div>
          <label class="block text-muted mb-1">Auto-Breakeven Trigger (R, 0 = Off)</label>
          <input v-model.number="form.auto_be_rr" type="number" step="0.25" min="0" max="3" class="tfx-input w-full px-3 py-2 tfx-num" />
        </div>
        <div>
          <label class="block text-muted mb-1">Sizing Mode</label>
          <select v-model="form.sizing_mode" class="tfx-input w-full px-3 py-2">
            <option value="RISK_PERCENT">Dynamic Risk %</option>
            <option value="FIXED_LOT">Fixed Lot</option>
          </select>
        </div>
        <div>
          <label class="block text-muted mb-1">Risk / Trade (%)</label>
          <input v-model.number="form.risk_per_trade_pct" type="number" step="0.05" min="0.1" max="5" class="tfx-input w-full px-3 py-2 tfx-num" />
        </div>
        <div>
          <label class="block text-muted mb-1">Fixed Lot (jika Fixed Mode)</label>
          <input v-model.number="form.fixed_lot_size" type="number" step="0.01" min="0.01" class="tfx-input w-full px-3 py-2 tfx-num" />
        </div>
        <div>
          <label class="block text-muted mb-1">Daily DD Soft Pause (%)</label>
          <input v-model.number="form.daily_dd_soft_pause_pct" type="number" step="0.1" class="tfx-input w-full px-3 py-2 tfx-num" />
        </div>
        <div>
          <label class="block text-muted mb-1">Daily DD Hard Close (%)</label>
          <input v-model.number="form.daily_dd_hard_close_pct" type="number" step="0.1" class="tfx-input w-full px-3 py-2 tfx-num" />
        </div>
        <div>
          <label class="block text-muted mb-1">Max Daily Loss Limit (%)</label>
          <input v-model.number="form.max_daily_loss_pct" type="number" step="0.1" class="tfx-input w-full px-3 py-2 tfx-num" />
        </div>
        <div>
          <label class="block text-muted mb-1">Max Overall DD (%)</label>
          <input v-model.number="form.max_overall_dd_pct" type="number" step="0.5" class="tfx-input w-full px-3 py-2 tfx-num" />
        </div>
        <div>
          <label class="block text-muted mb-1">Max Open Positions</label>
          <input v-model.number="form.max_open_positions" type="number" min="1" max="20" class="tfx-input w-full px-3 py-2 tfx-num" />
        </div>
        <div>
          <label class="block text-muted mb-1">Minimal Risk:Reward (1:X)</label>
          <input v-model.number="form.min_rr_ratio" type="number" step="0.1" min="1" class="tfx-input w-full px-3 py-2 tfx-num" />
        </div>
      </div>

      <div class="pt-2 flex justify-end">
        <button
          type="submit"
          :disabled="saving"
          class="tfx-btn px-5 py-2.5 bg-accent text-accent-fg font-bold text-xs sm:text-sm flex items-center gap-2"
        >
          <Save class="w-4 h-4" />
          <span>{{ saving ? 'Menyimpan...' : 'Simpan & Reload Bot' }}</span>
        </button>
      </div>
    </form>

    <!-- Per-Symbol Session & Swap-Free Guard -->
    <section class="tfx-card p-4 sm:p-6 space-y-4">
      <h2 class="tfx-heading text-sm font-bold">Aturan Sesi DST &amp; Swap-Free Per Simbol</h2>

      <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div
          v-for="rule in symbolRules"
          :key="rule.id"
          class="p-4 rounded-btn bg-elevated border border-subtle space-y-3 text-xs"
        >
          <div class="flex items-center justify-between">
            <div class="font-bold text-sm tfx-num">{{ rule.canonical_symbol }} ({{ rule.broker_symbol }})</div>
            <label class="inline-flex items-center gap-2 font-semibold">
              <input
                type="checkbox"
                :checked="rule.is_enabled"
                @change="saveSymbolRule(rule.id, { is_enabled: ($event.target as HTMLInputElement).checked })"
              />
              <span>Aktif</span>
            </label>
          </div>

          <div class="grid grid-cols-2 gap-2 tfx-num text-secondary">
            <div>Max Spread: <strong class="text-primary">{{ rule.max_spread_points }} pt</strong></div>
            <div>Max Dev: <strong class="text-primary">{{ rule.max_deviation_points }} pt</strong></div>
          </div>

          <div class="flex flex-wrap gap-3 pt-1">
            <label class="inline-flex items-center gap-1.5">
              <input
                type="checkbox"
                :checked="rule.trade_24_7"
                @change="saveSymbolRule(rule.id, { trade_24_7: ($event.target as HTMLInputElement).checked, allow_weekend: ($event.target as HTMLInputElement).checked })"
              />
              <span>24/7 (Crypto)</span>
            </label>
            <label class="inline-flex items-center gap-1.5">
              <input
                type="checkbox"
                :checked="rule.auto_close_before_swap"
                @change="saveSymbolRule(rule.id, { auto_close_before_swap: ($event.target as HTMLInputElement).checked })"
              />
              <span>Auto-Close Before Swap ({{ rule.swap_close_utc_hhmm }} UTC)</span>
            </label>
          </div>
        </div>
      </div>
    </section>
  </div>
</template>
