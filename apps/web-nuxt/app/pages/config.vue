<script setup lang="ts">
import {
  CandlestickChart,
  FlaskConical,
  Info,
  RotateCcw,
  Save,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
} from 'lucide-vue-next'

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

const WALK_FORWARD_PRESETS: Record<string, Record<string, unknown>> = {
  SMC_V1: {
    htf_timeframe: 'H1',
    ltf_timeframe: 'M15',
    fractal_period: 3,
    fvg_min_gap_atr_mult: 0.25,
    max_fvg_age_htf_bars: 60,
    require_bos: false,
    require_sweep: false,
    sweep_lookback_ltf: 12,
    sl_buffer_atr_mult: 1.2,
    min_sl_atr_mult: 1.2,
    min_candle_atr_mult: 0.2,
    use_htf_ema_filter: true,
    htf_ema_period: 50,
    max_trades_per_zone: 1,
    cooldown_bars_after_sl: 4,
    min_rr_ratio: 2.5,
    auto_be_rr: 1.0,
    min_entry_score: 55,
  },
  SND_V1: {
    htf_timeframe: 'H1',
    ltf_timeframe: 'M15',
    base_body_max_atr_mult: 0.7,
    impulse_body_atr_mult: 1.2,
    max_zone_age_htf_bars: 80,
    sl_buffer_atr_mult: 1.0,
    min_sl_atr_mult: 1.0,
    min_candle_atr_mult: 0.2,
    require_pattern: true,
    use_htf_ema_filter: true,
    htf_ema_period: 50,
    max_trades_per_zone: 1,
    cooldown_bars_after_sl: 4,
    min_rr_ratio: 2.0,
    auto_be_rr: 1.0,
    min_entry_score: 55,
  },
  SNR_MULTI_TF_V1: {
    htf_timeframe: 'H1',
    ltf_timeframe: 'M15',
    fractal_period: 3,
    min_zone_touches: 2,
    zone_padding_atr_mult: 0.4,
    sl_buffer_atr_mult: 1.0,
    min_candle_atr_mult: 0.2,
    use_htf_ema_filter: true,
    htf_ema_period: 50,
    max_trades_per_zone: 1,
    cooldown_bars_after_sl: 4,
    min_rr_ratio: 2.0,
    auto_be_rr: 0,
    min_entry_score: 55,
  },
}

const ALL_TF_OPTIONS = [
  { code: 'M1', label: 'M1 (1 Menit)', minutes: 1 },
  { code: 'M3', label: 'M3 (3 Menit)', minutes: 3 },
  { code: 'M5', label: 'M5 (5 Menit)', minutes: 5 },
  { code: 'M15', label: 'M15 (15 Menit)', minutes: 15 },
  { code: 'M30', label: 'M30 (30 Menit)', minutes: 30 },
  { code: 'H1', label: 'H1 (1 Jam)', minutes: 60 },
  { code: 'H4', label: 'H4 (4 Jam)', minutes: 240 },
  { code: 'D1', label: 'D1 (1 Hari)', minutes: 1440 },
]

function tfMinutes(code: unknown): number {
  return ALL_TF_OPTIONS.find((t) => t.code === String(code || 'M15'))?.minutes ?? 15
}

function applyMultiTfPreset(htf: string, ltf: string, label: string) {
  strategyParams.htf_timeframe = htf
  strategyParams.ltf_timeframe = ltf
  showToast('ok', `Preset Multi-TF ${label} (${htf} -> ${ltf}) diterapkan. Klik Simpan untuk mengaktifkan!`)
}

const isUltraFastScalping = computed(() =>
  ['M1', 'M3'].includes(String(strategyParams.ltf_timeframe || '')),
)

const activeTab = ref<'strategy' | 'risk'>('strategy')
const saving = ref(false)
const strategies = ref<StrategyCatalogItem[]>([])

const strategyCode = ref<string>('SMC_V1')
const strategyParams = reactive<Record<string, unknown>>({
  ...WALK_FORWARD_PRESETS.SMC_V1,
})

const riskForm = reactive({
  sizing_mode: 'RISK_PERCENT' as 'RISK_PERCENT' | 'FIXED_LOT',
  risk_per_trade_pct: 0.5,
  fixed_lot_size: 0.01,
  daily_dd_soft_pause_pct: 2.2,
  daily_dd_hard_close_pct: 2.7,
  max_daily_loss_pct: 3.0,
  max_overall_dd_pct: 8.0,
  max_open_positions: 2,
  max_positions_per_symbol: 1,
  max_total_open_risk_pct: 3.0,
  min_rr_ratio: 2.0,
  max_margin_usage_pct: 50.0,
  min_margin_level_pct: 300.0,
})

function applyRiskPreset(mode: 'prop_safe' | 'multi_pos_5_7') {
  if (mode === 'prop_safe') {
    riskForm.risk_per_trade_pct = 0.5
    riskForm.daily_dd_soft_pause_pct = 2.2
    riskForm.daily_dd_hard_close_pct = 2.7
    riskForm.max_daily_loss_pct = 3.0
    riskForm.max_overall_dd_pct = 8.0
    riskForm.max_open_positions = 2
    riskForm.max_positions_per_symbol = 1
    riskForm.max_total_open_risk_pct = 3.0
    riskForm.min_rr_ratio = 2.0
    showToast('ok', 'Preset Prop-Firm Safe (Max DD 3%, 1 pos/simbol, RR 1:2) diterapkan. Klik Simpan!')
  } else {
    riskForm.risk_per_trade_pct = 1.0
    riskForm.daily_dd_soft_pause_pct = 5.0
    riskForm.daily_dd_hard_close_pct = 6.5
    riskForm.max_daily_loss_pct = 7.0
    riskForm.max_overall_dd_pct = 15.0
    riskForm.max_open_positions = 10
    riskForm.max_positions_per_symbol = 5
    riskForm.max_total_open_risk_pct = 6.0
    riskForm.min_rr_ratio = 1.5
    showToast('ok', 'Preset Multi-Position Growth (Max Rugi 5-7%, hingga 5 pos/simbol, RR 1:1.5) diterapkan. Klik Simpan!')
  }
}

function hydrateStrategyParams(code: string, overrides: Record<string, unknown> = {}) {
  const preset = WALK_FORWARD_PRESETS[code] || WALK_FORWARD_PRESETS.SMC_V1
  const catalog = strategies.value.find((s) => s.code === code)
  const merged = {
    ...preset,
    ...(catalog?.default_params || {}),
    ...overrides,
  }
  for (const key of Object.keys(strategyParams)) {
    delete strategyParams[key]
  }
  Object.assign(strategyParams, merged)
}

onMounted(async () => {
  const { data } = await client
    .from('strategy_catalog')
    .select('code, name, description, default_params, is_enabled')
    .eq('is_enabled', true)
    .order('code')
  strategies.value = (data as StrategyCatalogItem[]) || []
  if (botConfig.value) {
    hydrateStrategyParams(
      botConfig.value.strategy_code,
      (botConfig.value.strategy_params as Record<string, unknown>) || {},
    )
  }
})

watch(
  botConfig,
  (cfg) => {
    if (!cfg) return
    strategyCode.value = cfg.strategy_code
    hydrateStrategyParams(
      cfg.strategy_code,
      (cfg.strategy_params as Record<string, unknown>) || {},
    )
    riskForm.sizing_mode = cfg.sizing_mode
    riskForm.risk_per_trade_pct = Number(cfg.risk_per_trade_pct)
    riskForm.fixed_lot_size = Number(cfg.fixed_lot_size)
    riskForm.daily_dd_soft_pause_pct = Number(cfg.daily_dd_soft_pause_pct)
    riskForm.daily_dd_hard_close_pct = Number(cfg.daily_dd_hard_close_pct)
    riskForm.max_daily_loss_pct = Number(cfg.max_daily_loss_pct)
    riskForm.max_overall_dd_pct = Number(cfg.max_overall_dd_pct)
    riskForm.max_open_positions = Number(cfg.max_open_positions)
    riskForm.max_positions_per_symbol = Number(cfg.max_positions_per_symbol)
    const rawCap = (cfg.strategy_params as Record<string, unknown>)?.max_total_open_risk_pct
    riskForm.max_total_open_risk_pct = rawCap ? Number(rawCap) : Number(cfg.max_daily_loss_pct)
    riskForm.min_rr_ratio = Number(cfg.min_rr_ratio)
    riskForm.max_margin_usage_pct = Number(cfg.max_margin_usage_pct)
    riskForm.min_margin_level_pct = Number(cfg.min_margin_level_pct)
  },
  { immediate: true },
)

function selectStrategy(code: string) {
  strategyCode.value = code
  if (botConfig.value && botConfig.value.strategy_code === code) {
    hydrateStrategyParams(code, (botConfig.value.strategy_params as Record<string, unknown>) || {})
  } else {
    hydrateStrategyParams(code, {})
  }
}

function applyWalkForwardPreset() {
  const preset = WALK_FORWARD_PRESETS[strategyCode.value]
  if (!preset) return
  for (const key of Object.keys(strategyParams)) {
    delete strategyParams[key]
  }
  Object.assign(strategyParams, { ...preset })
  showToast('ok', `Preset optimal Walk-Forward diterapkan untuk ${strategyCode.value}. Klik Simpan untuk mengaktifkan.`)
}

async function saveStrategyConfig() {
  if (!botConfig.value || !activeAccount.value) return
  if (tfMinutes(strategyParams.htf_timeframe) < tfMinutes(strategyParams.ltf_timeframe)) {
    showToast('err', 'HTF Timeframe (Zona) harus lebih besar atau sama dengan LTF Timeframe (Eksekusi).')
    return
  }
  saving.value = true
  try {
    const cleanParams: Record<string, unknown> = { ...strategyParams }
    const autoBe = Number(cleanParams.auto_be_rr ?? 0)
    if (autoBe > 0) {
      cleanParams.auto_be_rr = autoBe
    } else {
      delete cleanParams.auto_be_rr
    }
    const stratMinRr = Number(cleanParams.min_rr_ratio ?? riskForm.min_rr_ratio)

    const { error } = await client
      .from('bot_configs')
      .update({
        strategy_code: strategyCode.value,
        strategy_params: cleanParams,
        min_rr_ratio: Math.min(riskForm.min_rr_ratio, stratMinRr),
      })
      .eq('id', botConfig.value.id)
    if (error) {
      showToast('err', `Validasi DB menolak config strategi: ${error.message}`)
      return
    }
    await sendCommand('RELOAD_CONFIG', {}, 120)
    await loadAccountDashboard()
    showToast('ok', `Strategi ${strategyCode.value} & parameter tersimpan. Chart zona otomatis diperbarui!`)
  } finally {
    saving.value = false
  }
}

async function saveRiskConfig() {
  if (!botConfig.value || !activeAccount.value) return
  saving.value = true
  try {
    const { max_total_open_risk_pct: openRiskCap, ...dbRiskFields } = riskForm
    const updatedParams = {
      ...(botConfig.value.strategy_params || {}),
      max_total_open_risk_pct: openRiskCap,
      min_rr_ratio: riskForm.min_rr_ratio,
    }
    const { error } = await client
      .from('bot_configs')
      .update({ ...dbRiskFields, strategy_params: updatedParams })
      .eq('id', botConfig.value.id)
    if (error) {
      showToast('err', `Validasi DB menolak config risk: ${error.message}`)
      return
    }
    await sendCommand('RELOAD_CONFIG', {}, 120)
    await loadAccountDashboard()
    showToast('ok', '8-Gate Risk & Multi-Position Cap disimpan + RELOAD_CONFIG dikirim.')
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

const zoneGuideText = computed(() => {
  if (strategyCode.value === 'SMC_V1') {
    return 'Menandai kotak Bullish & Bearish Fair Value Gap (FVG) dari HTF + garis EMA HTF + opsional Break of Structure (BOS) & Liquidity Sweep.'
  }
  if (strategyCode.value === 'SND_V1') {
    return 'Menandai zona fresh Demand (DBR/RBR) dan Supply (RBD/DBD) hasil candle impulsif HTF + filter tren EMA.'
  }
  return 'Menandai pita Support & Resistance multi-touch terkonfirmasi fraktal HTF tanpa repaint + filter tren EMA.'
})
</script>

<template>
  <div class="space-y-5">
    <!-- Header & Quick Links -->
    <div class="flex flex-wrap items-center justify-between gap-3">
      <div>
        <h1 class="tfx-heading text-base font-bold">Strategy Config &amp; Risk Rules</h1>
        <p class="text-xs text-muted">
          Atur strategi, parameter zona anti-repaint, dan 8-Gate Risk Guard secara langsung tanpa ubah kode.
        </p>
      </div>

      <div class="flex flex-wrap items-center gap-2">
        <NuxtLink
          to="/chart"
          class="tfx-btn px-3 py-1.5 bg-elevated text-primary text-xs font-semibold flex items-center gap-1.5 min-h-[38px]"
        >
          <CandlestickChart class="w-3.5 h-3.5 text-accent" />
          <span>Lihat Chart &amp; Zones</span>
        </NuxtLink>
        <NuxtLink
          to="/backtests"
          class="tfx-btn px-3 py-1.5 bg-surface text-secondary hover:text-primary text-xs font-semibold flex items-center gap-1.5 min-h-[38px]"
        >
          <FlaskConical class="w-3.5 h-3.5" />
          <span>Backtest Lab</span>
        </NuxtLink>
      </div>
    </div>

    <!-- 2-Tab Navigation -->
    <div class="flex items-center gap-2 border-b border-subtle pb-2">
      <button
        type="button"
        class="tfx-btn px-4 py-2 text-xs font-bold flex items-center gap-1.5"
        :class="activeTab === 'strategy' ? 'bg-accent text-accent-fg' : 'bg-surface text-secondary hover:text-primary'"
        @click="activeTab = 'strategy'"
      >
        <SlidersHorizontal class="w-3.5 h-3.5" />
        <span>Strategy Lab &amp; Params</span>
      </button>
      <button
        type="button"
        class="tfx-btn px-4 py-2 text-xs font-bold flex items-center gap-1.5"
        :class="activeTab === 'risk' ? 'bg-accent text-accent-fg' : 'bg-surface text-secondary hover:text-primary'"
        @click="activeTab = 'risk'"
      >
        <ShieldCheck class="w-3.5 h-3.5" />
        <span>8-Gate Risk &amp; Sessions</span>
      </button>
    </div>

    <!-- TAB 1: STRATEGY LAB & PARAMETER EDITOR -->
    <form
      v-if="activeTab === 'strategy' && botConfig"
      class="space-y-4"
      @submit.prevent="saveStrategyConfig"
    >
      <!-- Strategy Cards Selector -->
      <section class="tfx-card p-4 sm:p-5 space-y-3">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <h2 class="tfx-heading text-sm font-bold">1. Pilih Mesin Strategi</h2>
          <button
            type="button"
            class="tfx-btn px-3 py-1.5 bg-elevated text-accent text-xs font-bold flex items-center gap-1.5"
            @click="applyWalkForwardPreset"
          >
            <RotateCcw class="w-3.5 h-3.5" />
            <span>Pakai Preset Optimal Walk-Forward</span>
          </button>
        </div>

        <div class="grid grid-cols-1 md:grid-cols-3 gap-3">
          <button
            v-for="s in strategies"
            :key="s.code"
            type="button"
            class="text-left p-3.5 rounded-btn border transition-colors space-y-1.5"
            :class="
              strategyCode === s.code
                ? 'border-accent bg-elevated'
                : 'border-subtle bg-canvas hover:bg-elevated'
            "
            @click="selectStrategy(s.code)"
          >
            <div class="flex items-center justify-between gap-2">
              <span class="font-bold text-xs tfx-num text-primary">{{ s.code }}</span>
              <span
                v-if="s.code === 'SMC_V1'"
                class="px-2 py-0.5 rounded-badge bg-profit/20 text-profit text-[10px] font-bold flex items-center gap-1"
              >
                <Sparkles class="w-2.5 h-2.5" />
                <span>OOS PF 1.96</span>
              </span>
            </div>
            <div class="text-xs font-semibold text-primary">{{ s.name }}</div>
            <p class="text-[11px] text-secondary leading-relaxed">{{ s.description }}</p>
          </button>
        </div>

        <div class="p-3 rounded-btn bg-canvas border border-subtle text-xs text-secondary flex items-start gap-2">
          <Info class="w-4 h-4 text-accent shrink-0 mt-0.5" />
          <span><strong>Zone Marking di Chart:</strong> {{ zoneGuideText }}</span>
        </div>
      </section>

      <!-- Dynamic Parameters Form -->
      <section class="tfx-card p-4 sm:p-5 space-y-4">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <h2 class="tfx-heading text-sm font-bold">2. Parameter Strategi ({{ strategyCode }})</h2>
          <span class="text-[11px] text-muted">
            Divalidasi Pydantic v2 di Python Bot Engine sebelum aktif.
          </span>
        </div>

        <!-- Multi-Timeframe Quick Presets -->
        <div class="flex flex-wrap items-center gap-2 text-[11px]">
          <span class="text-muted font-semibold">Preset Multi-TF:</span>
          <button
            type="button"
            class="tfx-btn px-2.5 py-1 bg-elevated text-secondary hover:text-primary font-semibold"
            @click="applyMultiTfPreset('M15', 'M1', 'Scalping')"
          >
            Scalping (M15 &rarr; M1)
          </button>
          <button
            type="button"
            class="tfx-btn px-2.5 py-1 bg-elevated text-secondary hover:text-primary font-semibold"
            @click="applyMultiTfPreset('H1', 'M5', 'Fast Intraday')"
          >
            Fast (H1 &rarr; M5)
          </button>
          <button
            type="button"
            class="tfx-btn px-2.5 py-1 bg-elevated text-accent font-bold"
            @click="applyMultiTfPreset('H1', 'M15', 'Standard')"
          >
            Standard (H1 &rarr; M15)
          </button>
          <button
            type="button"
            class="tfx-btn px-2.5 py-1 bg-elevated text-secondary hover:text-primary font-semibold"
            @click="applyMultiTfPreset('D1', 'H4', 'Swing')"
          >
            Swing (D1 &rarr; H4)
          </button>
        </div>

        <div
          v-if="isUltraFastScalping"
          class="p-3 rounded-btn border border-warning bg-canvas text-xs text-warning flex items-start gap-2"
        >
          <Info class="w-4 h-4 shrink-0 mt-0.5" />
          <span>
            <strong>Catatan Scalping M1/M3:</strong> Pada timeframe sangat cepat, spread broker (mis. BTCUSDm 640 pt) memakan porsi lebih besar dari jarak SL. Pastikan Spread Guard &amp; Total Open Risk Cap tetap aktif.
          </span>
        </div>

        <!-- Common Parameters -->
        <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5 text-xs">
          <div>
            <label class="block text-muted mb-1">HTF Timeframe (Zona &amp; Bias)</label>
            <select v-model="strategyParams.htf_timeframe" class="tfx-input w-full px-3 py-2">
              <option v-for="t in ALL_TF_OPTIONS" :key="t.code" :value="t.code">
                {{ t.label }}
              </option>
            </select>
          </div>
          <div>
            <label class="block text-muted mb-1">LTF Timeframe (Eksekusi)</label>
            <select v-model="strategyParams.ltf_timeframe" class="tfx-input w-full px-3 py-2">
              <option v-for="t in ALL_TF_OPTIONS" :key="t.code" :value="t.code">
                {{ t.label }}
              </option>
            </select>
          </div>
          <div>
            <label class="block text-muted mb-1">Target Min RR (1:X)</label>
            <input
              v-model.number="strategyParams.min_rr_ratio"
              type="number"
              step="0.1"
              min="1"
              max="10"
              class="tfx-input w-full px-3 py-2 tfx-num"
            />
          </div>
          <div>
            <label class="block text-muted mb-1">Auto-Breakeven Trigger (R, 0=Off)</label>
            <input
              v-model.number="strategyParams.auto_be_rr"
              type="number"
              step="0.25"
              min="0"
              max="3"
              class="tfx-input w-full px-3 py-2 tfx-num"
            />
          </div>

          <div>
            <label class="block text-muted mb-1">SL Buffer (x ATR)</label>
            <input
              v-model.number="strategyParams.sl_buffer_atr_mult"
              type="number"
              step="0.1"
              min="0.1"
              max="4"
              class="tfx-input w-full px-3 py-2 tfx-num"
            />
          </div>
          <div>
            <label class="block text-muted mb-1">Periode HTF EMA</label>
            <input
              v-model.number="strategyParams.htf_ema_period"
              type="number"
              min="10"
              max="200"
              class="tfx-input w-full px-3 py-2 tfx-num"
            />
          </div>
          <div>
            <label class="block text-muted mb-1">Cooldown Setelah SL (Bar)</label>
            <input
              v-model.number="strategyParams.cooldown_bars_after_sl"
              type="number"
              min="0"
              max="50"
              class="tfx-input w-full px-3 py-2 tfx-num"
            />
          </div>
          <div>
            <label class="block text-muted mb-1">Max Trade / Zona</label>
            <input
              v-model.number="strategyParams.max_trades_per_zone"
              type="number"
              min="1"
              max="5"
              class="tfx-input w-full px-3 py-2 tfx-num"
            />
          </div>
          <div class="sm:col-span-2">
            <label class="block text-muted mb-1">Filter Skor Risiko Minimum Bot (Entry Gate)</label>
            <select v-model.number="strategyParams.min_entry_score" class="tfx-input w-full px-3 py-2">
              <option :value="0">0+ (Semua Setup Valid 8-Gate)</option>
              <option :value="55">55+ (Minimal MEDIUM RISK - Rekomendasi)</option>
              <option :value="80">80+ (Hanya LOW RISK / Setup A+)</option>
            </select>
          </div>
        </div>

        <!-- Strategy-Specific Parameters -->
        <div class="pt-3 border-t border-subtle space-y-3">
          <div class="text-xs font-bold text-secondary">Parameter Khusus {{ strategyCode }}</div>

          <!-- SMC_V1 -->
          <div v-if="strategyCode === 'SMC_V1'" class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5 text-xs">
            <div>
              <label class="block text-muted mb-1">FVG Min Gap (x ATR)</label>
              <input v-model.number="strategyParams.fvg_min_gap_atr_mult" type="number" step="0.05" min="0.1" max="2" class="tfx-input w-full px-3 py-2 tfx-num" />
            </div>
            <div>
              <label class="block text-muted mb-1">Max Umur FVG (HTF Bar)</label>
              <input v-model.number="strategyParams.max_fvg_age_htf_bars" type="number" min="10" max="300" class="tfx-input w-full px-3 py-2 tfx-num" />
            </div>
            <div>
              <label class="block text-muted mb-1">Min Jarak SL (x ATR)</label>
              <input v-model.number="strategyParams.min_sl_atr_mult" type="number" step="0.1" min="0.2" max="5" class="tfx-input w-full px-3 py-2 tfx-num" />
            </div>
            <div>
              <label class="block text-muted mb-1">Sweep Lookback (LTF Bar)</label>
              <input v-model.number="strategyParams.sweep_lookback_ltf" type="number" min="3" max="60" class="tfx-input w-full px-3 py-2 tfx-num" />
            </div>
            <label class="inline-flex items-center gap-2 pt-1 cursor-pointer">
              <input v-model="strategyParams.use_htf_ema_filter" type="checkbox" />
              <span>Filter Tren HTF EMA</span>
            </label>
            <label class="inline-flex items-center gap-2 pt-1 cursor-pointer">
              <input v-model="strategyParams.require_bos" type="checkbox" />
              <span>Wajib Konfirmasi BOS</span>
            </label>
            <label class="inline-flex items-center gap-2 pt-1 cursor-pointer">
              <input v-model="strategyParams.require_sweep" type="checkbox" />
              <span>Wajib Liquidity Sweep</span>
            </label>
          </div>

          <!-- SND_V1 -->
          <div v-else-if="strategyCode === 'SND_V1'" class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5 text-xs">
            <div>
              <label class="block text-muted mb-1">Max Body Base (x ATR)</label>
              <input v-model.number="strategyParams.base_body_max_atr_mult" type="number" step="0.05" min="0.15" max="2" class="tfx-input w-full px-3 py-2 tfx-num" />
            </div>
            <div>
              <label class="block text-muted mb-1">Min Body Impulse (x ATR)</label>
              <input v-model.number="strategyParams.impulse_body_atr_mult" type="number" step="0.1" min="0.4" max="5" class="tfx-input w-full px-3 py-2 tfx-num" />
            </div>
            <div>
              <label class="block text-muted mb-1">Max Umur Zona (HTF Bar)</label>
              <input v-model.number="strategyParams.max_zone_age_htf_bars" type="number" min="10" max="300" class="tfx-input w-full px-3 py-2 tfx-num" />
            </div>
            <div>
              <label class="block text-muted mb-1">Min Jarak SL (x ATR)</label>
              <input v-model.number="strategyParams.min_sl_atr_mult" type="number" step="0.1" min="0.2" max="5" class="tfx-input w-full px-3 py-2 tfx-num" />
            </div>
            <label class="inline-flex items-center gap-2 pt-1 cursor-pointer">
              <input v-model="strategyParams.use_htf_ema_filter" type="checkbox" />
              <span>Filter Tren HTF EMA</span>
            </label>
            <label class="inline-flex items-center gap-2 pt-1 cursor-pointer">
              <input v-model="strategyParams.require_pattern" type="checkbox" />
              <span>Wajib Pinbar/Engulfing</span>
            </label>
          </div>

          <!-- SNR_MULTI_TF_V1 -->
          <div v-else class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5 text-xs">
            <div>
              <label class="block text-muted mb-1">Fractal Period (Bar)</label>
              <input v-model.number="strategyParams.fractal_period" type="number" min="2" max="10" class="tfx-input w-full px-3 py-2 tfx-num" />
            </div>
            <div>
              <label class="block text-muted mb-1">Min Sentuhan Zona</label>
              <input v-model.number="strategyParams.min_zone_touches" type="number" min="1" max="6" class="tfx-input w-full px-3 py-2 tfx-num" />
            </div>
            <div>
              <label class="block text-muted mb-1">Ketebalan Pita (x ATR)</label>
              <input v-model.number="strategyParams.zone_padding_atr_mult" type="number" step="0.05" min="0.1" max="2" class="tfx-input w-full px-3 py-2 tfx-num" />
            </div>
            <label class="inline-flex items-center gap-2 pt-5 cursor-pointer">
              <input v-model="strategyParams.use_htf_ema_filter" type="checkbox" />
              <span>Filter Tren HTF EMA</span>
            </label>
          </div>
        </div>

        <div class="pt-3 border-t border-subtle flex flex-wrap items-center justify-between gap-3">
          <p class="text-[11px] text-muted">
            Tips anti-overfitting: evaluasi perubahan parameter minimal 20-30 trade di Backtest Lab sebelum dipakai di dana real.
          </p>
          <button
            type="submit"
            :disabled="saving"
            class="tfx-btn px-5 py-2.5 bg-accent text-accent-fg font-bold text-xs sm:text-sm flex items-center gap-2"
          >
            <Save class="w-4 h-4" />
            <span>{{ saving ? 'Menyimpan...' : 'Simpan Strategi & Update Chart' }}</span>
          </button>
        </div>
      </section>
    </form>

    <!-- TAB 2: 8-GATE RISK GUARD & SYMBOL SESSION RULES -->
    <div v-else-if="activeTab === 'risk' && botConfig" class="space-y-5">
      <form class="tfx-card p-4 sm:p-6 space-y-4" @submit.prevent="saveRiskConfig">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <h2 class="tfx-heading text-sm font-bold">8-Gate Risk Guard &amp; Multi-Position Cap</h2>
          <div class="flex flex-wrap items-center gap-2">
            <button
              type="button"
              class="tfx-btn px-3 py-1.5 bg-elevated text-secondary hover:text-primary text-[11px] font-semibold"
              @click="applyRiskPreset('prop_safe')"
            >
              Preset Prop-Firm (3%)
            </button>
            <button
              type="button"
              class="tfx-btn px-3 py-1.5 bg-elevated text-accent text-[11px] font-bold"
              @click="applyRiskPreset('multi_pos_5_7')"
            >
              Preset Multi-Posisi (Max Rugi 5-7%, RR 1:1.5)
            </button>
          </div>
        </div>

        <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4 text-xs">
          <div>
            <label class="block text-muted mb-1">Sizing Mode</label>
            <select v-model="riskForm.sizing_mode" class="tfx-input w-full px-3 py-2">
              <option value="RISK_PERCENT">Dynamic Risk %</option>
              <option value="FIXED_LOT">Fixed Lot</option>
            </select>
          </div>
          <div>
            <label class="block text-muted mb-1">Risk / Trade (%)</label>
            <input v-model.number="riskForm.risk_per_trade_pct" type="number" step="0.05" min="0.1" max="5" class="tfx-input w-full px-3 py-2 tfx-num" />
          </div>
          <div>
            <label class="block text-muted mb-1">Fixed Lot (jika Fixed Mode)</label>
            <input v-model.number="riskForm.fixed_lot_size" type="number" step="0.01" min="0.01" class="tfx-input w-full px-3 py-2 tfx-num" />
          </div>
          <div>
            <label class="block text-muted mb-1">Daily DD Soft Pause (%)</label>
            <input v-model.number="riskForm.daily_dd_soft_pause_pct" type="number" step="0.1" class="tfx-input w-full px-3 py-2 tfx-num" />
          </div>
          <div>
            <label class="block text-muted mb-1">Daily DD Hard Close (%)</label>
            <input v-model.number="riskForm.daily_dd_hard_close_pct" type="number" step="0.1" class="tfx-input w-full px-3 py-2 tfx-num" />
          </div>
          <div>
            <label class="block text-muted mb-1">Max Daily Loss Limit (%)</label>
            <input v-model.number="riskForm.max_daily_loss_pct" type="number" step="0.1" class="tfx-input w-full px-3 py-2 tfx-num" />
          </div>
          <div>
            <label class="block text-muted mb-1">Max Overall DD (%)</label>
            <input v-model.number="riskForm.max_overall_dd_pct" type="number" step="0.5" class="tfx-input w-full px-3 py-2 tfx-num" />
          </div>
          <div>
            <label class="block text-muted mb-1">Max Open Positions (Total)</label>
            <input v-model.number="riskForm.max_open_positions" type="number" min="1" max="20" class="tfx-input w-full px-3 py-2 tfx-num" />
          </div>
          <div>
            <label class="block text-muted mb-1">Max Positions / Simbol</label>
            <input v-model.number="riskForm.max_positions_per_symbol" type="number" min="1" max="10" class="tfx-input w-full px-3 py-2 tfx-num" />
          </div>
          <div>
            <label class="block text-muted mb-1">Max Total Open Risk Cap (%)</label>
            <input v-model.number="riskForm.max_total_open_risk_pct" type="number" step="0.5" min="1" max="15" class="tfx-input w-full px-3 py-2 tfx-num" />
          </div>
          <div>
            <label class="block text-muted mb-1">Minimal Risk:Reward (1:X)</label>
            <input v-model.number="riskForm.min_rr_ratio" type="number" step="0.1" min="1" class="tfx-input w-full px-3 py-2 tfx-num" />
          </div>
        </div>

        <div class="pt-2 flex justify-end">
          <button
            type="submit"
            :disabled="saving"
            class="tfx-btn px-5 py-2.5 bg-accent text-accent-fg font-bold text-xs sm:text-sm flex items-center gap-2"
          >
            <Save class="w-4 h-4" />
            <span>{{ saving ? 'Menyimpan...' : 'Simpan 8-Gate Risk & Reload Bot' }}</span>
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
  </div>
</template>
