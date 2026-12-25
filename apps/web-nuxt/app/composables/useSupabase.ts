import { createClient, type SupabaseClient, type User } from '@supabase/supabase-js'

let cachedClient: SupabaseClient | null = null

export function useSupabase() {
  const config = useRuntimeConfig()
  const user = useState<User | null>('tfx_auth_user', () => null)
  const authReady = useState<boolean>('tfx_auth_ready', () => false)

  if (!cachedClient) {
    const url = String(config.public.supabaseUrl || '')
    const anonKey = String(config.public.supabaseAnonKey || '')
    cachedClient = createClient(url, anonKey, {
      auth: {
        persistSession: true,
        autoRefreshToken: true,
      },
    })
  }

  async function ensureSession(): Promise<User | null> {
    if (!cachedClient) return null
    const { data, error } = await cachedClient.auth.getUser()
    if (error) {
      user.value = null
    } else {
      user.value = data.user
    }
    authReady.value = true
    return user.value
  }

  async function signInWithPassword(email: string, password: string) {
    if (!cachedClient) return { error: 'Supabase client unavailable' }
    const { data, error } = await cachedClient.auth.signInWithPassword({ email, password })
    if (error) return { error: error.message }
    user.value = data.user
    authReady.value = true
    return { error: null }
  }

  async function signOut() {
    if (!cachedClient) return
    await cachedClient.auth.signOut()
    user.value = null
    await navigateTo('/login')
  }

  return {
    client: cachedClient,
    user,
    authReady,
    ensureSession,
    signInWithPassword,
    signOut,
  }
}
