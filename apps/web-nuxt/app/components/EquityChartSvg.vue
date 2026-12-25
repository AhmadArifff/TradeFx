<script setup lang="ts">
import type { EquityPoint } from '~/types/database'

const props = defineProps<{
  points: EquityPoint[]
  currency: string
}>()

const emit = defineEmits<{
  (e: 'changeRange', range: '7D' | '30D' | 'ALL'): void
}>()

const activeRange = ref<'7D' | '30D' | 'ALL'>('7D')

function selectRange(r: '7D' | '30D' | 'ALL') {
  activeRange.value = r
  emit('changeRange', r)
}

const width = 640
const height = 180
const pad = 16

const chartGeom = computed(() => {
  if (props.points.length < 2) return null
  const equities = props.points.map((p) => Number(p.equity))
  const minVal = Math.min(...equities)
  const maxVal = Math.max(...equities)
  const span = Math.max(1e-6, maxVal - minVal)

  const coords = props.points.map((p, idx) => {
    const x = pad + (idx / (props.points.length - 1)) * (width - pad * 2)
    const y = height - pad - ((Number(p.equity) - minVal) / span) * (height - pad * 2)
    return { x, y, equity: Number(p.equity), time: p.bucket_time }
  })

  const polyline = coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(' ')
  const area = `${coords[0].x.toFixed(1)},${height - pad} ${polyline} ${coords[coords.length - 1].x.toFixed(1)},${height - pad}`
  const isPositive = equities[equities.length - 1] >= equities[0]
  return { polyline, area, minVal, maxVal, isPositive }
})
</script>

<template>
  <div class="tfx-card p-4 sm:p-5 space-y-4">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <div>
        <h2 class="tfx-heading font-bold text-sm">Equity Curve</h2>
        <p class="text-xs text-muted">Server-downsampled snapshots ({{ currency }})</p>
      </div>
      <div class="flex items-center gap-1 bg-elevated p-1 rounded-btn border border-subtle">
        <button
          v-for="r in (['7D', '30D', 'ALL'] as const)"
          :key="r"
          type="button"
          class="px-3 py-1 text-xs font-semibold rounded-btn min-h-[32px]"
          :class="activeRange === r ? 'bg-accent text-accent-fg' : 'text-secondary hover:text-primary'"
          @click="selectRange(r)"
        >
          {{ r }}
        </button>
      </div>
    </div>

    <div v-if="chartGeom" class="w-full overflow-hidden">
      <svg
        :viewBox="`0 0 ${width} ${height}`"
        class="w-full h-44 sm:h-52"
        role="img"
        aria-label="Equity curve chart"
      >
        <polygon
          :points="chartGeom.area"
          :fill="chartGeom.isPositive ? 'var(--color-profit)' : 'var(--color-loss)'"
          fill-opacity="0.14"
        />
        <polyline
          :points="chartGeom.polyline"
          fill="none"
          :stroke="chartGeom.isPositive ? 'var(--color-profit)' : 'var(--color-loss)'"
          stroke-width="2.5"
          stroke-linejoin="round"
          stroke-linecap="round"
        />
      </svg>
      <div class="flex justify-between text-xs text-muted tfx-num pt-1">
        <span>Low: {{ chartGeom.minVal.toLocaleString() }} {{ currency }}</span>
        <span>High: {{ chartGeom.maxVal.toLocaleString() }} {{ currency }}</span>
      </div>
    </div>

    <div
      v-else
      class="h-40 rounded-btn bg-elevated border border-subtle flex flex-col items-center justify-center text-center p-4"
    >
      <p class="text-sm font-medium text-secondary">Belum ada snapshot equity tercatat</p>
      <p class="text-xs text-muted mt-1">
        Grafik otomatis terisi setiap 15 menit saat Python Bot Engine online & terhubung ke Supabase.
      </p>
    </div>
  </div>
</template>
