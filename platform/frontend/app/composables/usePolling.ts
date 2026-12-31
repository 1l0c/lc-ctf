import { getCurrentScope, onScopeDispose, ref } from 'vue'

export interface PollingOptions {
  /** Run once right away (default true). */
  immediate?: boolean
}

/**
 * Calls `fn` every `intervalMs` while the tab is visible. Hidden tabs pause polling; on return
 * it polls at once. Calls never overlap.
 */
export function usePolling(
  fn: () => Promise<unknown>,
  intervalMs: number,
  options: PollingOptions = {},
) {
  const error = ref<unknown>(null)
  const running = ref(false)
  let timer: ReturnType<typeof setTimeout> | null = null
  let inflight: Promise<void> | null = null
  let active = false

  const isHidden = () => typeof document !== 'undefined' && document.visibilityState === 'hidden'

  function clear() {
    if (timer) clearTimeout(timer)
    timer = null
  }

  function schedule() {
    clear()
    if (!active || isHidden()) return
    timer = setTimeout(() => {
      void tick()
    }, intervalMs)
  }

  async function tick(): Promise<void> {
    if (inflight) return inflight
    inflight = (async () => {
      try {
        await fn()
        error.value = null
      } catch (err) {
        error.value = err
      } finally {
        inflight = null
        schedule()
      }
    })()
    return inflight
  }

  function onVisibility() {
    if (!active) return
    if (isHidden()) clear()
    else void tick()
  }

  function start() {
    if (active) return
    active = true
    running.value = true
    if (typeof document !== 'undefined') {
      document.addEventListener('visibilitychange', onVisibility)
    }
    if (options.immediate === false) schedule()
    else void tick()
  }

  function stop() {
    active = false
    running.value = false
    clear()
    if (typeof document !== 'undefined') {
      document.removeEventListener('visibilitychange', onVisibility)
    }
  }

  if (getCurrentScope()) onScopeDispose(stop)

  return { start, stop, refresh: tick, error, running }
}
