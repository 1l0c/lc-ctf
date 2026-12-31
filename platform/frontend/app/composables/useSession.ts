import { computed, ref, shallowRef } from 'vue'
import type { Event, Team, Viewer } from '~/graphql/types'
import { useServices } from '~/services'

// Shared, app-wide state: the viewer (team, staff flag) and the event timer.
const viewer = shallowRef<Viewer | null>(null)
const event = shallowRef<Event | null>(null)
const fetchedAt = ref(0)
const error = shallowRef<unknown>(null)
let pending: Promise<void> | null = null

async function refresh(): Promise<void> {
  if (pending) return pending
  pending = (async () => {
    try {
      const data = await useServices().event.getSession()
      viewer.value = data.viewer
      event.value = data.event
      fetchedAt.value = Date.now()
      error.value = null
    } catch (err) {
      error.value = err
      throw err
    } finally {
      pending = null
    }
  })()
  return pending
}

async function ensureLoaded(): Promise<void> {
  if (viewer.value) return
  await refresh()
}

function setTeam(team: Team | null) {
  viewer.value = { ...(viewer.value ?? { isStaff: false }), team }
}

function reset() {
  viewer.value = null
  event.value = null
  fetchedAt.value = 0
  error.value = null
  pending = null
}

export function useSession() {
  return {
    viewer,
    event,
    fetchedAt,
    error,
    team: computed(() => viewer.value?.team ?? null),
    isStaff: computed(() => !!viewer.value?.isStaff),
    refresh,
    ensureLoaded,
    setTeam,
    reset,
  }
}
