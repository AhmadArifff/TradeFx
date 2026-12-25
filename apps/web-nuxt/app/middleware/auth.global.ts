export default defineNuxtRouteMiddleware(async (to) => {
  if (to.path === '/login') return

  const { user, authReady, ensureSession } = useSupabase()
  if (!authReady.value) {
    await ensureSession()
  }
  if (!user.value) {
    return navigateTo('/login')
  }
})
