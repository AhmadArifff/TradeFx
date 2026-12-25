<script setup lang="ts">
const { initTheme } = useTheme()
const fatalError = ref<string | null>(null)

onMounted(() => {
  initTheme()
})

onErrorCaptured((err) => {
  console.error('[TradeFX ErrorBoundary]', err)
  fatalError.value = err instanceof Error ? err.message : 'Unexpected UI error occurred.'
  return false
})

function reloadApp() {
  fatalError.value = null
  window.location.reload()
}
</script>

<template>
  <div class="min-h-screen bg-canvas text-primary">
    <div
      v-if="fatalError"
      class="flex min-h-screen items-center justify-center p-4"
    >
      <div class="tfx-card max-w-md w-full p-6 space-y-4">
        <h1 class="tfx-heading text-loss text-base font-bold">Application Recovery</h1>
        <p class="text-sm text-secondary">{{ fatalError }}</p>
        <button
          type="button"
          class="tfx-btn bg-accent text-accent-fg px-4 py-2 text-sm font-semibold w-full"
          @click="reloadApp"
        >
          Reload TradeFX
        </button>
      </div>
    </div>
    <NuxtLayout v-else>
      <NuxtPage />
    </NuxtLayout>
  </div>
</template>
