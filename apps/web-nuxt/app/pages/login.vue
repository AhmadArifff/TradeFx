<script setup lang="ts">
import { Lock, Monitor, ShieldCheck, Sparkles, Sun } from 'lucide-vue-next'
import type { ThemeId } from '~/types/database'

definePageMeta({ layout: false })

const { signInWithPassword, ensureSession, user } = useSupabase()
const { theme, setTheme } = useTheme()

const email = ref('')
const password = ref('')
const submitting = ref(false)
const errorMsg = ref<string | null>(null)

const themeOptions: Array<{ id: ThemeId; label: string; icon: Component }> = [
  { id: 'pixel', label: 'Pixel 8-Bit', icon: Sparkles },
  { id: 'dark', label: 'Dark Terminal', icon: Monitor },
  { id: 'fintech', label: 'Clean Fintech', icon: Sun },
]

onMounted(async () => {
  await ensureSession()
  if (user.value) {
    await navigateTo('/')
  }
})

async function handleLogin() {
  errorMsg.value = null
  if (!email.value.trim() || !password.value) {
    errorMsg.value = 'Email dan password wajib diisi.'
    return
  }
  submitting.value = true
  try {
    const res = await signInWithPassword(email.value.trim(), password.value)
    if (res.error) {
      errorMsg.value = res.error
      return
    }
    await navigateTo('/')
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <div class="min-h-screen bg-canvas text-primary flex flex-col justify-between p-4 sm:p-6">
    <!-- Top Theme Switcher -->
    <div class="max-w-md w-full mx-auto flex items-center justify-between pt-2">
      <div class="flex items-center gap-2.5">
        <div class="h-8 w-8 bg-accent text-accent-fg rounded-btn flex items-center justify-center font-bold tfx-num text-xs">
          TF
        </div>
        <span class="tfx-heading font-bold text-sm">TradeFX</span>
      </div>
      <div class="flex items-center bg-surface border border-subtle rounded-btn p-0.5">
        <button
          v-for="opt in themeOptions"
          :key="opt.id"
          type="button"
          class="px-2.5 py-1.5 rounded-btn text-xs font-semibold flex items-center gap-1 min-h-[36px]"
          :class="theme === opt.id ? 'bg-accent text-accent-fg' : 'text-secondary hover:text-primary'"
          @click="setTheme(opt.id)"
        >
          <component :is="opt.icon" class="w-3.5 h-3.5" />
          <span class="hidden sm:inline">{{ opt.label }}</span>
        </button>
      </div>
    </div>

    <!-- Login Card -->
    <main class="max-w-md w-full mx-auto my-auto py-8">
      <div class="tfx-card p-6 sm:p-8 space-y-6">
        <div class="space-y-2">
          <div class="inline-flex items-center gap-2 text-xs text-barakah font-semibold">
            <ShieldCheck class="w-4 h-4" />
            <span>Supabase Auth + Owner RLS Protected</span>
          </div>
          <h1 class="tfx-heading text-lg font-bold">Masuk ke Cockpit</h1>
          <p class="text-xs sm:text-sm text-secondary">
            Pantau robot MT5 (XAUUSD & BTCUSD), kendalikan rem darurat, dan kelola Barakah 50/50 Journal.
          </p>
        </div>

        <form class="space-y-4" @submit.prevent="handleLogin">
          <div class="space-y-1.5">
            <label for="login-email" class="block text-xs font-medium text-secondary">Email Owner</label>
            <input
              id="login-email"
              v-model="email"
              type="email"
              autocomplete="email"
              required
              placeholder="owner@domain.com"
              class="tfx-input w-full px-3.5 py-2.5 text-sm"
            />
          </div>

          <div class="space-y-1.5">
            <label for="login-password" class="block text-xs font-medium text-secondary">Password</label>
            <input
              id="login-password"
              v-model="password"
              type="password"
              autocomplete="current-password"
              required
              placeholder="Masukkan password akun Supabase"
              class="tfx-input w-full px-3.5 py-2.5 text-sm"
            />
          </div>

          <div
            v-if="errorMsg"
            class="p-3 rounded-btn border border-loss bg-elevated text-xs text-loss font-medium"
            role="alert"
          >
            {{ errorMsg }}
          </div>

          <button
            type="submit"
            :disabled="submitting"
            class="tfx-btn w-full bg-accent text-accent-fg font-bold text-sm flex items-center justify-center gap-2 disabled:opacity-50"
          >
            <Lock class="w-4 h-4" />
            <span>{{ submitting ? 'Memverifikasi...' : 'Masuk Cockpit' }}</span>
          </button>
        </form>
      </div>
    </main>

    <footer class="max-w-md w-full mx-auto text-center text-[11px] text-muted pb-2">
      Zero-Exposed-Port Command Bus &middot; Hedging Mode &middot; 8-Gate Risk Guard
    </footer>
  </div>
</template>
