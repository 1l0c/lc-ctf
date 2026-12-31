import {
  computed,
  getCurrentScope,
  onScopeDispose,
  ref,
  toValue,
  watch,
  type MaybeRefOrGetter,
} from 'vue'

export interface CountdownOptions {
  /** When false the countdown holds its value (for example while the event is paused). */
  running?: MaybeRefOrGetter<boolean>
  /**
   * Changes whenever fresh data arrives (for example a fetch timestamp), so the countdown
   * resyncs even when the server sends the same number twice.
   */
  syncKey?: MaybeRefOrGetter<unknown>
}

/**
 * Counts down locally, once a second, from a server-provided `remainingSeconds`.
 * Each new value (or sync key) restarts the count from that value.
 */
export function useCountdown(
  source: MaybeRefOrGetter<number | null | undefined>,
  options: CountdownOptions = {},
) {
  const base = ref<number | null>(null)
  const startedAt = ref(Date.now())
  const now = ref(Date.now())
  const isRunning = () => (options.running === undefined ? true : !!toValue(options.running))

  watch(
    () => [toValue(source), toValue(options.syncKey), isRunning()] as const,
    ([seconds]) => {
      base.value = seconds == null ? null : Math.max(0, Math.floor(seconds))
      startedAt.value = Date.now()
      now.value = startedAt.value
    },
    { immediate: true },
  )

  const timer = setInterval(() => {
    now.value = Date.now()
  }, 1000)
  if (getCurrentScope()) onScopeDispose(() => clearInterval(timer))

  const remaining = computed<number | null>(() => {
    if (base.value == null) return null
    if (!isRunning()) return base.value
    const elapsed = Math.floor((now.value - startedAt.value) / 1000)
    return Math.max(0, base.value - elapsed)
  })

  const expired = computed(() => remaining.value === 0)

  /** Restarts the count from a known value, for example right after a mutation. */
  function reset(seconds: number | null) {
    base.value = seconds == null ? null : Math.max(0, Math.floor(seconds))
    startedAt.value = Date.now()
    now.value = startedAt.value
  }

  return { remaining, expired, reset, stop: () => clearInterval(timer) }
}
