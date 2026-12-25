<script setup lang="ts">
const props = defineProps<{
  usedPct: number
  limitPct: number
  softPausePct: number
  hardClosePct: number
  resetTz: string
}>()

const { theme } = useTheme()

const remainingRatio = computed(() => {
  if (props.limitPct <= 0) return 0
  return Math.max(0, Math.min(1, (props.limitPct - props.usedPct) / props.limitPct))
})

const remainingPct = computed(() => Math.round(remainingRatio.value * 100))

const totalSegments = 10
const filledSegments = computed(() => Math.round(remainingRatio.value * totalSegments))

const barColorClass = computed(() => {
  if (props.usedPct >= props.hardClosePct) return 'bg-loss'
  if (props.usedPct >= props.softPausePct) return 'bg-warning'
  return 'bg-profit'
})

const resetCountdown = ref('--h --m')

function updateCountdown() {
  const now = new Date()
  const nextUtcMidnight = new Date(
    Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate() + 1, 0, 0, 0),
  )
  const diffMs = Math.max(0, nextUtcMidnight.getTime() - now.getTime())
  const hrs = Math.floor(diffMs / 3_600_000)
  const mins = Math.floor((diffMs % 3_600_000) / 60_000)
  resetCountdown.value = `${String(hrs).padStart(2, '0')}h ${String(mins).padStart(2, '0')}m`
}

let timer: ReturnType<typeof setInterval> | null = null
onMounted(() => {
  updateCountdown()
  timer = setInterval(updateCountdown, 30_000)
})
onUnmounted(() => {
  if (timer) clearInterval(timer)
})
</script>

<template>
  <div class="space-y-2">
    <div class="flex items-center justify-between text-xs">
      <span class="text-muted font-medium">
        {{ theme === 'pixel' ? 'DD HP' : 'Daily DD Budget' }}
      </span>
      <span class="tfx-num font-bold" :class="usedPct >= softPausePct ? 'text-warning' : 'text-profit'">
        {{ remainingPct }}% safe
      </span>
    </div>

    <!-- Pixel Theme: Segmented RPG HP Bar -->
    <div
      v-if="theme === 'pixel'"
      class="grid grid-cols-10 gap-1 p-1 bg-canvas border-2 border-subtle"
      role="progressbar"
      :aria-valuenow="remainingPct"
      aria-valuemin="0"
      aria-valuemax="100"
    >
      <div
        v-for="idx in totalSegments"
        :key="idx"
        class="h-3.5 transition-colors"
        :class="idx <= filledSegments ? barColorClass : 'bg-elevated opacity-40'"
      />
    </div>

    <!-- Dark Terminal & Clean Fintech: Precision / Soft Progress Bar -->
    <div
      v-else
      class="w-full h-2.5 bg-elevated overflow-hidden"
      :class="theme === 'fintech' ? 'rounded-full' : 'rounded-sm'"
      role="progressbar"
      :aria-valuenow="remainingPct"
      aria-valuemin="0"
      aria-valuemax="100"
    >
      <div
        class="h-full transition-all duration-300"
        :class="[barColorClass, theme === 'fintech' ? 'rounded-full' : '']"
        :style="{ width: `${remainingPct}%` }"
      />
    </div>

    <div class="flex items-center justify-between text-[11px] text-muted tfx-num">
      <span>Used {{ usedPct.toFixed(2) }}% / {{ limitPct.toFixed(1) }}%</span>
      <span>Reset {{ resetCountdown }} ({{ resetTz }})</span>
    </div>
  </div>
</template>
