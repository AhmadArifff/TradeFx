import type { ThemeId } from '~/types/database'

const STORAGE_KEY = 'tradefx_theme'

const STATUS_LABELS: Record<ThemeId, Record<string, string>> = {
  pixel: {
    RUNNING: 'HUNTING',
    PAUSED: 'RESTING',
    CIRCUIT_BREAKER_TRIPPED: 'SHIELDED',
    OFFLINE: 'KO',
    DEGRADED: 'LAG',
    NEVER_CONNECTED: 'IDLE',
    ONLINE: 'ONLINE',
  },
  dark: {
    RUNNING: 'ACTIVE',
    PAUSED: 'PAUSED',
    CIRCUIT_BREAKER_TRIPPED: 'CB_TRIP',
    OFFLINE: 'OFFLINE',
    DEGRADED: 'DEGRADED',
    NEVER_CONNECTED: 'STANDBY',
    ONLINE: 'ONLINE',
  },
  fintech: {
    RUNNING: 'Running',
    PAUSED: 'Paused',
    CIRCUIT_BREAKER_TRIPPED: 'Protected',
    OFFLINE: 'Offline',
    DEGRADED: 'Slow',
    NEVER_CONNECTED: 'Not Linked',
    ONLINE: 'Connected',
  },
}

export function useTheme() {
  const theme = useState<ThemeId>('tfx_theme', () => 'pixel')
  const { client, user } = useSupabase()

  function applyDomTheme(next: ThemeId) {
    if (import.meta.client) {
      document.documentElement.setAttribute('data-theme', next)
      localStorage.setItem(STORAGE_KEY, next)
    }
  }

  function initTheme() {
    if (!import.meta.client) return
    const saved = localStorage.getItem(STORAGE_KEY) as ThemeId | null
    const valid: ThemeId = saved === 'pixel' || saved === 'dark' || saved === 'fintech' ? saved : 'pixel'
    theme.value = valid
    applyDomTheme(valid)
  }

  async function setTheme(next: ThemeId) {
    theme.value = next
    applyDomTheme(next)
    if (user.value) {
      await client.from('user_preferences').upsert(
        {
          user_id: user.value.id,
          active_theme: next,
        },
        { onConflict: 'user_id' },
      )
    }
  }

  function statusLabel(rawState: string): string {
    return STATUS_LABELS[theme.value]?.[rawState] || rawState
  }

  return {
    theme,
    initTheme,
    setTheme,
    statusLabel,
  }
}
