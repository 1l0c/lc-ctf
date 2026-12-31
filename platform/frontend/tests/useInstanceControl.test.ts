import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { effectScope, nextTick, ref } from 'vue'
import { RESTART_COOLDOWN_SECONDS, useInstanceControl } from '~/composables/useInstanceControl'
import { setServices } from '~/services'
import { ApiError } from '~/services/api'
import type { Instance } from '~/graphql/types'
import { fakeServices } from './helpers'

const running = (seconds = 900, url = 'http://127.0.0.1:20017'): Instance => ({
  state: 'RUNNING',
  url,
  port: 20017,
  remainingSeconds: seconds,
})
const stopped: Instance = { state: 'STOPPED', url: null, port: null, remainingSeconds: null }

function setup(initial: Instance | null, run = vi.fn()) {
  fakeServices({ instances: { run } })
  const server = ref<Instance | null>(initial)
  const syncKey = ref(0)
  const scope = effectScope()
  const control = scope.run(() => useInstanceControl('price-tag', server, { syncKey }))!
  return { control, server, syncKey, scope, run }
}

/** A promise we resolve by hand, to observe the busy state. */
function deferred<T>() {
  let resolve!: (v: T) => void
  const promise = new Promise<T>((r) => (resolve = r))
  return { promise, resolve }
}

describe('useInstanceControl', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => {
    vi.useRealTimers()
    setServices(null)
  })

  it('at the two-instance limit, offers the most recent one and replaces it on confirm', async () => {
    const limit = {
      ok: false,
      error: 'instance_limit',
      message: 'Your team already runs 2 instances; stop one first.',
      instance: null,
      running: [
        { labSlug: 'notes', labTitle: 'Notes' },
        { labSlug: 'search', labTitle: 'Search' },
      ],
    }
    const run = vi
      .fn()
      .mockResolvedValueOnce(limit)
      .mockResolvedValueOnce({ ok: true, instance: stopped })
      .mockResolvedValueOnce({ ok: true, instance: running() })
    const { control, scope } = setup(null, run)

    expect(await control.start()).toBe(false)
    // A question for the team, not an error message.
    expect(control.errorCode.value).toBeNull()
    expect(control.limitRunning.value?.[0]).toEqual({ labSlug: 'notes', labTitle: 'Notes' })

    expect(await control.replaceRunning()).toBe(true)
    expect(run.mock.calls.map((c) => c.slice(0, 2))).toEqual([
      ['start', 'price-tag'],
      ['stop', 'notes'],
      ['start', 'price-tag'],
    ])
    expect(control.limitRunning.value).toBeNull()
    expect(control.status.value).toBe('running')
    scope.stop()
  })

  it('at the limit, stops the instance the team picked', async () => {
    const limit = {
      ok: false,
      error: 'instance_limit',
      instance: null,
      running: [
        { labSlug: 'notes', labTitle: 'Notes' },
        { labSlug: 'search', labTitle: 'Search' },
      ],
    }
    const run = vi
      .fn()
      .mockResolvedValueOnce(limit)
      .mockResolvedValueOnce({ ok: true, instance: stopped })
      .mockResolvedValueOnce({ ok: true, instance: running() })
    const { control, scope } = setup(null, run)

    await control.start()
    // A lab that is not in the list is never stopped.
    expect(await control.replaceRunning('price-tag')).toBe(false)
    expect(run).toHaveBeenCalledTimes(1)

    expect(await control.replaceRunning('search')).toBe(true)
    expect(run.mock.calls.map((c) => c.slice(0, 2))).toEqual([
      ['start', 'price-tag'],
      ['stop', 'search'],
      ['start', 'price-tag'],
    ])
    scope.stop()
  })

  it('declining at the limit changes nothing, and a failed stop is reported', async () => {
    const limit = {
      ok: false,
      error: 'instance_limit',
      instance: null,
      running: [{ labSlug: 'notes', labTitle: 'Notes' }],
    }
    const run = vi
      .fn()
      .mockResolvedValueOnce(limit)
      .mockResolvedValueOnce(limit)
      .mockResolvedValueOnce({ ok: false, error: 'spawner_error', message: 'Could not stop.' })
    const { control, scope } = setup(null, run)

    await control.start()
    control.dismissLimit()
    expect(control.limitRunning.value).toBeNull()
    expect(run).toHaveBeenCalledTimes(1)
    expect(control.status.value).toBe('stopped')

    await control.start()
    expect(await control.replaceRunning()).toBe(false)
    expect(control.errorCode.value).toBe('spawner_error')
    expect(run).toHaveBeenCalledTimes(3) // no second start after the failed stop
    scope.stop()
  })

  it('starts stopped; only Start is allowed', () => {
    const { control, scope } = setup(null)
    expect(control.status.value).toBe('stopped')
    expect(control.canStart.value).toBe(true)
    expect(control.canExtend.value).toBe(false)
    expect(control.canRestart.value).toBe(false)
    expect(control.canStop.value).toBe(false)
    expect(control.url.value).toBeNull()
    scope.stop()
  })

  it('stopped -> busy(start) -> starting -> running (via poll)', async () => {
    const pending = deferred<any>()
    const { control, server, syncKey, scope, run } = setup(
      stopped,
      vi.fn(() => pending.promise),
    )
    const started = control.start()
    expect(control.status.value).toBe('busy')
    expect(control.pendingAction.value).toBe('start')
    expect(control.canStart.value).toBe(false)
    // A second click while busy is ignored.
    expect(await control.extend()).toBe(false)

    pending.resolve({
      ok: true,
      instance: { state: 'STARTING', url: null, port: 20017, remainingSeconds: 900 },
    })
    expect(await started).toBe(true)
    expect(run).toHaveBeenCalledWith('start', 'price-tag')
    expect(control.status.value).toBe('starting')
    expect(control.url.value).toBeNull()

    server.value = running(895)
    syncKey.value++
    await nextTick()
    expect(control.status.value).toBe('running')
    expect(control.url.value).toBe('http://127.0.0.1:20017')
    expect(control.remaining.value).toBe(895)
    scope.stop()
  })

  it('ignores poll results while an action is in flight', async () => {
    const pending = deferred<any>()
    const { control, server, syncKey, scope } = setup(
      running(),
      vi.fn(() => pending.promise),
    )
    void control.stop()
    server.value = running(800)
    syncKey.value++
    await nextTick()
    expect(control.status.value).toBe('busy')
    pending.resolve({ ok: true, instance: stopped })
    await vi.advanceTimersByTimeAsync(0)
    expect(control.status.value).toBe('stopped')
    scope.stop()
  })

  it('surfaces the payload message and keeps the state on failure', async () => {
    const { control, scope } = setup(
      stopped,
      vi.fn().mockResolvedValue({
        ok: false,
        error: 'instance_limit',
        message: 'Your team already runs 3 instances.',
      }),
    )
    expect(await control.start()).toBe(false)
    expect(control.status.value).toBe('stopped')
    expect(control.errorCode.value).toBe('instance_limit')
    expect(control.errorMessage.value).toBe('Your team already runs 3 instances.')
    control.clearError()
    expect(control.errorCode.value).toBeNull()
    scope.stop()
  })

  it('reports network failures by code', async () => {
    const { control, scope } = setup(
      stopped,
      vi.fn().mockRejectedValue(new ApiError('offline', 'network')),
    )
    await control.start()
    expect(control.errorCode.value).toBe('network')
    expect(control.errorMessage.value).toBeNull()
    scope.stop()
  })

  it('disables Restart for 10 seconds after a restart', async () => {
    const { control, scope } = setup(
      running(),
      vi.fn().mockResolvedValue({ ok: true, instance: running(900, 'http://127.0.0.1:20020') }),
    )
    expect(control.canRestart.value).toBe(true)
    await control.restart()
    expect(control.url.value).toBe('http://127.0.0.1:20020')
    expect(control.restartCooldownLeft.value).toBe(RESTART_COOLDOWN_SECONDS)
    expect(control.canRestart.value).toBe(false)
    expect(control.canExtend.value).toBe(true)
    vi.advanceTimersByTime(4000)
    expect(control.restartCooldownLeft.value).toBe(6)
    vi.advanceTimersByTime(6000)
    expect(control.restartCooldownLeft.value).toBe(0)
    expect(control.canRestart.value).toBe(true)
    scope.stop()
  })

  it('extends: the countdown restarts from the new remaining time', async () => {
    const { control, scope } = setup(
      running(60),
      vi.fn().mockResolvedValue({ ok: true, instance: running(660) }),
    )
    vi.advanceTimersByTime(10_000)
    expect(control.remaining.value).toBe(50)
    expect(control.nearExpiry.value).toBe(true)
    await control.extend()
    expect(control.remaining.value).toBe(660)
    expect(control.nearExpiry.value).toBe(false)
    scope.stop()
  })

  it('counts down locally and treats an expired instance as stopped', () => {
    const { control, scope } = setup(running(3))
    expect(control.status.value).toBe('running')
    vi.advanceTimersByTime(3000)
    expect(control.expired.value).toBe(true)
    expect(control.status.value).toBe('stopped')
    expect(control.canStart.value).toBe(true)
    expect(control.url.value).toBeNull()
    scope.stop()
  })
})
