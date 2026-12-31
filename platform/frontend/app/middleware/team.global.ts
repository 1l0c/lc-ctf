import { useSession } from '~/composables/useSession'

/**
 * Sends viewers without a team to /join (staff may browse without one). Staff-only pages
 * (meta.staffOnly) are not redirected: they show a "sign in as facilitator" state themselves,
 * so a facilitator who is not signed in yet (and has no team) gets the link to Django admin.
 */
export default defineNuxtRouteMiddleware(async (to) => {
  const session = useSession()
  try {
    await session.ensureLoaded()
  } catch {
    // The backend is unreachable: let the page render; the layout shows a connection alert.
    return
  }
  const viewer = session.viewer.value
  if (!viewer || to.meta.staffOnly) return
  if (!viewer.team && !viewer.isStaff && to.path !== '/join') {
    return navigateTo('/join')
  }
})
