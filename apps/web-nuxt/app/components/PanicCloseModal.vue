<script setup lang="ts">
import { AlertTriangle, X } from 'lucide-vue-next'
import type { ConnectionStatus } from '~/types/database'

const props = defineProps<{
  open: boolean
  mode: 'BOT_ONLY' | 'ALL_INCLUDING_MANUAL'
  connectionStatus: ConnectionStatus
  openPositionsCount: number
  magicNumber: number
}>()

const emit = defineEmits<{
  (e: 'close'): void
  (e: 'confirm'): void
}>()

const confirmPhrase = ref('')

watch(
  () => props.open,
  (isOpen) => {
    if (isOpen) confirmPhrase.value = ''
  },
)

const canConfirm = computed(() => {
  if (props.mode === 'BOT_ONLY') return true
  return confirmPhrase.value.trim().toUpperCase() === 'CLOSE ALL'
})
</script>

<template>
  <div
    v-if="open"
    class="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4"
    role="dialog"
    aria-modal="true"
  >
    <div class="tfx-card max-w-md w-full p-5 sm:p-6 space-y-4">
      <div class="flex items-start justify-between gap-3">
        <div class="flex items-center gap-2 text-loss">
          <AlertTriangle class="w-5 h-5 shrink-0" />
          <h3 class="tfx-heading font-bold text-sm">
            {{ mode === 'BOT_ONLY' ? 'Konfirmasi Panic Close Bot' : 'DARURAT: Close All Positions' }}
          </h3>
        </div>
        <button
          type="button"
          class="p-1 text-muted hover:text-primary"
          aria-label="Tutup dialog"
          @click="emit('close')"
        >
          <X class="w-5 h-5" />
        </button>
      </div>

      <div
        v-if="connectionStatus === 'OFFLINE' || connectionStatus === 'NEVER_CONNECTED'"
        class="p-3 rounded-btn border border-loss bg-elevated text-xs text-loss font-medium"
      >
        PERINGATAN: Bot saat ini berstatus {{ connectionStatus }}. Perintah memiliki TTL 60 detik dan
        akan EXPIRED (tidak tereksekusi) jika bot tidak online. Tutup posisi langsung di terminal MT5!
      </div>

      <p class="text-xs sm:text-sm text-secondary leading-relaxed">
        <template v-if="mode === 'BOT_ONLY'">
          Perintah ini hanya menutup posisi terbuka dengan Magic Number
          <strong class="tfx-num text-primary">#{{ magicNumber }}</strong> ({{ openPositionsCount }} posisi)
          dan otomatis mengubah bot ke status <strong>PAUSED</strong>. Posisi manual kamu aman.
        </template>
        <template v-else>
          Perintah ini akan menutup <strong>SELURUH posisi terbuka di MT5 termasuk trade manual</strong>
          dan memaksa bot ke status <strong>PAUSED</strong>. Ketik <code class="tfx-num text-loss">CLOSE ALL</code>
          di bawah untuk melanjutkan.
        </template>
      </p>

      <div v-if="mode === 'ALL_INCLUDING_MANUAL'" class="space-y-1.5">
        <label class="text-xs text-muted block" for="panic-phrase">Ketik CLOSE ALL</label>
        <input
          id="panic-phrase"
          v-model="confirmPhrase"
          type="text"
          placeholder="CLOSE ALL"
          class="tfx-input w-full px-3 py-2 text-sm tfx-num uppercase"
        />
      </div>

      <div class="flex items-center justify-end gap-2 pt-2">
        <button
          type="button"
          class="tfx-btn px-4 py-2 text-xs sm:text-sm bg-elevated text-secondary"
          @click="emit('close')"
        >
          Batal
        </button>
        <button
          type="button"
          class="tfx-btn px-4 py-2 text-xs sm:text-sm font-bold bg-loss text-white disabled:opacity-40"
          :disabled="!canConfirm"
          @click="emit('confirm')"
        >
          Eksekusi Panic Close
        </button>
      </div>
    </div>
  </div>
</template>
