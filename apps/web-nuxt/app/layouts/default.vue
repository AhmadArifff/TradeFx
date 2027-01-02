<script setup lang="ts">
import {
  Activity,
  BookOpen,
  CandlestickChart,
  FlaskConical,
  HeartHandshake,
  LogOut,
  Monitor,
  SlidersHorizontal,
  Sparkles,
  Sun,
} from 'lucide-vue-next'
import type { ThemeId } from '~/types/database'

const route = useRoute()
const { user, signOut } = useSupabase()
const { theme, setTheme } = useTheme()
const {
  accounts,
  selectedAccountId,
  toastMessage,
  loadAccounts,
  loadAccountDashboard,
  subscribeFilteredRealtime,
  unsubscribeRealtime,
} = useTradefxData()

const navItems = [
  { to: '/', label: 'Cockpit', short: 'Cockpit', icon: Activity },
  { to: '/chart', label: 'Chart & Zones', short: 'Chart', icon: CandlestickChart },
  { to: '/trades', label: 'Trade Journal', short: 'Trades', icon: BookOpen },
  { to: '/barakah', label: 'Barakah 50/50', short: 'Barakah', icon: HeartHandshake },
  { to: '/config', label: 'Strategy & Risk', short: 'Strategy', icon: SlidersHorizontal },
  { to: '/backtests', label: 'Backtest Lab', short: 'Tests', icon: FlaskConical },
]

const mobileNavItems = computed(() => navItems.slice(0, 5))

const themeOptions: Array<{ id: ThemeId; label: string; icon: Component }> = [
  { id: 'pixel', label: 'Pixel', icon: Sparkles },
  { id: 'dark', label: 'Dark', icon: Monitor },
  { id: 'fintech', label: 'Fintech', icon: Sun },
]

const onVisibilityChange = () => {
  if (document.visibilityState === 'hidden') {
    unsubscribeRealtime()
  } else {
    loadAccountDashboard()
    subscribeFilteredRealtime()
  }
}

watch(selectedAccountId, async (id) => {
  if (id) {
    await loadAccountDashboard()
    subscribeFilteredRealtime()
  }
})

onMounted(async () => {
  if (user.value) {
    await loadAccounts()
    if (selectedAccountId.value) {
      await loadAccountDashboard()
      subscribeFilteredRealtime()
    }
  }
  document.addEventListener('visibilitychange', onVisibilityChange)
})

onUnmounted(() => {
  unsubscribeRealtime()
  document.removeEventListener('visibilitychange', onVisibilityChange)
})
</script>

<template>
  <div class="min-h-screen bg-canvas text-primary flex flex-col lg:flex-row pb-20 lg:pb-0">
    <!-- Desktop Sidebar -->
    <aside class="hidden lg:flex lg:w-64 lg:flex-col border-r border-subtle bg-surface shrink-0">
      <div class="p-5 border-b border-subtle flex items-center gap-3">
        <div class="h-9 w-9 bg-accent text-accent-fg rounded-btn flex items-center justify-center font-bold tfx-num text-sm">
          TF
        </div>
        <div>
          <div class="tfx-heading font-bold text-sm">TradeFX</div>
          <div class="text-xs text-muted">MT5 Prop-Safe Cockpit</div>
        </div>
      </div>

      <nav class="flex-1 p-3 space-y-1.5" aria-label="Main Navigation">
        <NuxtLink
          v-for="item in navItems"
          :key="item.to"
          :to="item.to"
          class="flex items-center gap-3 px-3.5 py-2.5 rounded-btn text-sm font-medium min-h-[44px] transition-colors"
          :class="
            route.path === item.to
              ? 'bg-accent text-accent-fg font-semibold'
              : 'text-secondary hover:bg-elevated hover:text-primary'
          "
        >
          <component :is="item.icon" class="w-4 h-4 shrink-0" />
          <span>{{ item.label }}</span>
        </NuxtLink>
      </nav>

      <div class="p-4 border-t border-subtle space-y-3">
        <div class="text-xs text-muted truncate">{{ user?.email }}</div>
        <button
          type="button"
          class="tfx-btn w-full px-3 py-2 text-xs font-semibold text-secondary hover:text-loss flex items-center justify-center gap-2 bg-elevated"
          @click="signOut"
        >
          <LogOut class="w-4 h-4" />
          <span>Keluar</span>
        </button>
      </div>
    </aside>

    <!-- Main Workspace -->
    <div class="flex-1 flex flex-col min-w-0">
      <!-- Top Header -->
      <header class="sticky top-0 z-20 bg-surface border-b border-subtle px-3 sm:px-6 py-3 flex flex-wrap items-center justify-between gap-3">
        <div class="flex items-center gap-2.5 min-w-0">
          <div class="lg:hidden h-8 w-8 bg-accent text-accent-fg rounded-btn flex items-center justify-center font-bold tfx-num text-xs shrink-0">
            TF
          </div>
          <select
            v-if="accounts.length > 0"
            v-model="selectedAccountId"
            aria-label="Pilih Akun Trading"
            class="tfx-input px-3 py-1.5 text-xs sm:text-sm font-medium max-w-[220px] sm:max-w-[280px] truncate"
          >
            <option v-for="acc in accounts" :key="acc.id" :value="acc.id">
              {{ acc.label }} ({{ acc.account_type }})
            </option>
          </select>
          <span v-else class="text-xs sm:text-sm text-muted">Belum ada akun tertaut</span>
        </div>

        <!-- 3-Theme Instant Switcher -->
        <div class="flex items-center gap-2">
          <div
            class="flex items-center bg-elevated border border-subtle rounded-btn p-0.5"
            role="group"
            aria-label="Pilih Tema UI"
          >
            <button
              v-for="opt in themeOptions"
              :key="opt.id"
              type="button"
              class="px-2.5 py-1.5 rounded-btn text-xs font-semibold flex items-center gap-1.5 min-h-[36px] transition-colors"
              :class="
                theme === opt.id
                  ? 'bg-accent text-accent-fg'
                  : 'text-secondary hover:text-primary'
              "
              @click="setTheme(opt.id)"
            >
              <component :is="opt.icon" class="w-3.5 h-3.5" />
              <span class="hidden sm:inline">{{ opt.label }}</span>
            </button>
          </div>
          <button
            type="button"
            class="lg:hidden tfx-btn px-2.5 bg-elevated text-secondary"
            aria-label="Keluar"
            @click="signOut"
          >
            <LogOut class="w-4 h-4" />
          </button>
        </div>
      </header>

      <!-- Toast Feedback -->
      <div
        v-if="toastMessage"
        class="mx-3 sm:mx-6 mt-3 px-4 py-3 rounded-card border text-xs sm:text-sm font-medium"
        :class="
          toastMessage.type === 'ok'
            ? 'bg-surface border-profit text-profit'
            : 'bg-surface border-loss text-loss'
        "
        role="status"
      >
        {{ toastMessage.text }}
      </div>

      <!-- Page Content -->
      <main class="flex-1 p-3 sm:p-6 max-w-7xl w-full mx-auto">
        <slot />
      </main>
    </div>

    <!-- Mobile Bottom Nav (44px+ touch targets) -->
    <nav
      class="lg:hidden fixed bottom-0 inset-x-0 z-30 bg-surface border-t border-subtle grid grid-cols-5"
      aria-label="Mobile Navigation"
    >
      <NuxtLink
        v-for="item in mobileNavItems"
        :key="item.to"
        :to="item.to"
        class="flex flex-col items-center justify-center py-2 min-h-[56px] text-[10px] font-medium gap-1"
        :class="route.path === item.to ? 'text-accent font-bold' : 'text-muted'"
      >
        <component :is="item.icon" class="w-4 h-4" />
        <span>{{ item.short }}</span>
      </NuxtLink>
    </nav>
  </div>
</template>
