import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { effectScope } from 'vue'
import { usePolling } from '~/composables/usePolling'

function setVisibility(state: 'visible' | 'hidden') {
  Object.defineProperty(document, 'visibilityState', { value: state, configurable: true })
  document.dispatchEvent(new Event('visibilitychange'))
}

describe('usePolling', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    setVisibility('visible')
  })
  afterEach(() => {
    setVisibility('visible')
    vi.useRealTimers()
  })

  it('polls immediately and then every interval', async () => {
    const fn = vi.fn().mockResolvedValue(undefined)
    const scope = effectScope()
    const poller = scope.run(() => usePolling(fn, 5000))!
    poller.start()
    await vi.advanceTimersByTimeAsync(0)
    expect(fn).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(5000)
    expect(fn).toHaveBeenCalledTimes(2)
    await vi.advanceTimersByTimeAsync(10_000)
    expect(fn).toHaveBeenCalledTimes(4)
    scope.stop()
  })

  it('pauses while the tab is hidden and polls at once on return', async () => {
    const fn = vi.fn().mockResolvedValue(undefined)
    const scope = effectScope()
    const poller = scope.run(() => usePolling(fn, 5000))!
    poller.start()
    await vi.advanceTimersByTimeAsync(0)
    setVisibility('hidden')
    await vi.advanceTimersByTimeAsync(30_000)
    expect(fn).toHaveBeenCalledTimes(1)
    setVisibility('visible')
    await vi.advanceTimersByTimeAsync(0)
    expect(fn).toHaveBeenCalledTimes(2)
    scope.stop()
  })

  it('keeps polling after an error and exposes it', async () => {
    const fn = vi.fn().mockRejectedValueOnce(new Error('down')).mockResolvedValue(undefined)
    const scope = effectScope()
    const poller = scope.run(() => usePolling(fn, 1000))!
    poller.start()
    await vi.advanceTimersByTimeAsync(0)
    expect(poller.error.value).toBeInstanceOf(Error)
    await vi.advanceTimersByTimeAsync(1000)
    expect(poller.error.value).toBeNull()
    scope.stop()
    await vi.advanceTimersByTimeAsync(5000)
    expect(fn).toHaveBeenCalledTimes(2)
  })
})
