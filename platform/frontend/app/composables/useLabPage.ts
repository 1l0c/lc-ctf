import { ref, shallowRef, toValue, type MaybeRefOrGetter } from 'vue'
import type { Lab } from '~/graphql/types'
import { useServices } from '~/services'
import { ApiError } from '~/services/api'

/** Loads a lab once, then merges the polled state (tasks, stages, instance) into it. */
export function useLabPage(slug: MaybeRefOrGetter<string>) {
  const lab = shallowRef<Lab | null>(null)
  const loading = ref(false)
  const notFound = ref(false)
  const error = shallowRef<ApiError | null>(null)
  /** Bumped on every successful fetch; drives countdown resyncs. */
  const fetchedAt = ref(0)

  async function load(): Promise<void> {
    loading.value = true
    error.value = null
    try {
      const result = await useServices().labs.getLab(toValue(slug))
      lab.value = result
      notFound.value = !result
      fetchedAt.value = Date.now()
    } catch (err) {
      error.value = err instanceof ApiError ? err : new ApiError(String(err), 'network')
    } finally {
      loading.value = false
    }
  }

  /** Applies a fresh lab state (from polling or from a mutation payload). */
  function applyState(state: Partial<Lab> | null | undefined) {
    if (!state || !lab.value) return
    lab.value = { ...lab.value, ...state }
    fetchedAt.value = Date.now()
  }

  async function poll(): Promise<void> {
    if (!lab.value) return load()
    const state = await useServices().labs.getLabState(toValue(slug))
    if (state) applyState(state)
    else notFound.value = true
  }

  return { lab, loading, notFound, error, fetchedAt, load, poll, applyState }
}
