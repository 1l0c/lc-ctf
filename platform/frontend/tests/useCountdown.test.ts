import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { effectScope, nextTick, ref } from 'vue'
import { useCountdown } from '~/composables/useCountdown'
import { formatDuration } from '~/utils/time'

describe('useCountdown', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => vi.useRealTimers())

  function run<T>(fn: () => T) {
    const scope = effectScope()
    const result = scope.run(fn)!
    return { result, scope }
  }

  it('ticks down once a second and stops at zero', () => {
    const { result, scope } = run(() => useCountdown(3))
    expect(result.remaining.value).toBe(3)
    vi.advanceTimersByTime(1000)
    expect(result.remaining.value).toBe(2)
    vi.advanceTimersByTime(5000)
    expect(result.remaining.value).toBe(0)
    expect(result.expired.value).toBe(true)
    scope.stop()
  })

  it('resyncs when the server sends a new value', async () => {
    const source = ref<number | null>(100)
    const { result, scope } = run(() => useCountdown(source))
    vi.advanceTimersByTime(10_000)
    expect(result.remaining.value).toBe(90)
    source.value = 95
    await nextTick()
    expect(result.remaining.value).toBe(95)
    scope.stop()
  })

  it('resyncs on a new sync key even when the value is unchanged', async () => {
    const key = ref(1)
    const { result, scope } = run(() => useCountdown(60, { syncKey: key }))
    vi.advanceTimersByTime(5000)
    expect(result.remaining.value).toBe(55)
    key.value = 2
    await nextTick()
    expect(result.remaining.value).toBe(60)
    scope.stop()
  })

  it('holds its value while not running', async () => {
    const running = ref(false)
    const { result, scope } = run(() => useCountdown(120, { running }))
    vi.advanceTimersByTime(5000)
    expect(result.remaining.value).toBe(120)
    running.value = true
    await nextTick()
    vi.advanceTimersByTime(2000)
    expect(result.remaining.value).toBe(118)
    scope.stop()
  })

  it('returns null without a value and supports reset()', () => {
    const { result, scope } = run(() => useCountdown(null))
    expect(result.remaining.value).toBeNull()
    result.reset(10)
    vi.advanceTimersByTime(3000)
    expect(result.remaining.value).toBe(7)
    scope.stop()
  })

  it('stops its timer when the scope is disposed', () => {
    const { result, scope } = run(() => useCountdown(10))
    scope.stop()
    vi.advanceTimersByTime(3000)
    expect(vi.getTimerCount()).toBe(0)
    expect(result.remaining.value).toBe(10)
  })
})

describe('formatDuration', () => {
  it('formats minutes and hours', () => {
    expect(formatDuration(0)).toBe('0:00')
    expect(formatDuration(65)).toBe('1:05')
    expect(formatDuration(3725)).toBe('1:02:05')
    expect(formatDuration(86399)).toBe('23:59:59')
    expect(formatDuration(86400)).toBe('1d 00:00:00')
    expect(formatDuration(2 * 86400 + 3 * 3600 + 245)).toBe('2d 03:04:05')
    expect(formatDuration(365 * 86400 - 1)).toBe('364d 23:59:59')
    expect(formatDuration(365 * 86400)).toBe('1y 00:00:00')
    expect(formatDuration(603958673)).toBe('19y 55d 06:17:53')
    expect(formatDuration(null)).toBe('--:--')
    expect(formatDuration(-5)).toBe('0:00')
  })
})
