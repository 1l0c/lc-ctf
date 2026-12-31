import { computed, ref, shallowRef, toValue, watch, type MaybeRefOrGetter } from 'vue'
import type { Instance, RunningLab } from '~/graphql/types'
import type { InstanceAction } from '~/services/instances.service'
import { ApiError } from '~/services/api'
import { useServices } from '~/services'
import { useCountdown } from './useCountdown'

export const RESTART_COOLDOWN_SECONDS = 10
/** Extend is highlighted from two minutes before expiry (labs.md, Hosting). */
export const EXPIRY_WARNING_SECONDS = 120

/**
 * stopped  -> no instance (or it expired)
 * starting -> the spawner is bringing it up
 * running  -> usable, with a URL
 * busy     -> one of our own actions is in flight (`pendingAction` says which)
 */
export type InstanceStatus = 'stopped' | 'starting' | 'running' | 'busy'

const STOPPED: Instance = { state: 'STOPPED', url: null, port: null, expiresAt: null }

/** The instance panel's state machine, separate from its template so it can be tested. */
export function useInstanceControl(
  labSlug: MaybeRefOrGetter<string>,
  serverInstance: MaybeRefOrGetter<Instance | null | undefined>,
  options: { syncKey?: MaybeRefOrGetter<unknown>; onChange?: (i: Instance) => void } = {},
) {
  const instance = shallowRef<Instance>(toValue(serverInstance) ?? STOPPED)
  const pendingAction = ref<InstanceAction | null>(null)
  /** Error text from the server (`message`), or an ApiError code when there is none. */
  const errorMessage = ref<string | null>(null)
  const errorCode = ref<string | null>(null)
  const localSync = ref(0)
  /**
   * Set when a start is refused because the team already runs as many instances as allowed:
   * the running labs, most recently started first. The panel offers to stop one of them.
   */
  const limitRunning = shallowRef<RunningLab[] | null>(null)

  // Poll results replace local state, except while one of our actions is in flight.
  watch(
    () => [toValue(serverInstance), toValue(options.syncKey)] as const,
    ([next]) => {
      if (pendingAction.value) return
      instance.value = next ?? STOPPED
    },
  )

  const countdown = useCountdown(() => instance.value.remainingSeconds ?? null, {
    syncKey: () => [toValue(options.syncKey), localSync.value],
  })
  const restartCooldown = useCountdown(null as number | null)

  const expired = computed(
    () => instance.value.state !== 'STOPPED' && countdown.remaining.value === 0,
  )

  const status = computed<InstanceStatus>(() => {
    if (pendingAction.value) return 'busy'
    if (instance.value.state === 'STOPPED' || expired.value) return 'stopped'
    if (instance.value.state === 'STARTING') return 'starting'
    return 'running'
  })

  const restartCooldownLeft = computed(() => restartCooldown.remaining.value ?? 0)
  const nearExpiry = computed(
    () =>
      status.value === 'running' &&
      countdown.remaining.value != null &&
      countdown.remaining.value <= EXPIRY_WARNING_SECONDS,
  )

  const canStart = computed(() => status.value === 'stopped')
  const canExtend = computed(() => status.value === 'running' || status.value === 'starting')
  const canRestart = computed(
    () =>
      (status.value === 'running' || status.value === 'starting') &&
      restartCooldownLeft.value === 0,
  )
  const canStop = computed(() => status.value === 'running' || status.value === 'starting')
  const url = computed(() =>
    instance.value.state === 'RUNNING' && !expired.value ? (instance.value.url ?? null) : null,
  )

  async function run(action: InstanceAction): Promise<boolean> {
    if (pendingAction.value) return false
    pendingAction.value = action
    errorMessage.value = null
    errorCode.value = null
    try {
      const payload = await useServices().instances.run(action, toValue(labSlug))
      if (!payload.ok) {
        if (action === 'start' && payload.error === 'instance_limit' && payload.running?.length) {
          // Not an error to show: the panel asks which running instance to stop.
          limitRunning.value = payload.running
          return false
        }
        errorCode.value = payload.error ?? 'error'
        errorMessage.value = payload.message ?? null
        if (payload.instance) instance.value = payload.instance
        return false
      }
      instance.value = payload.instance ?? STOPPED
      localSync.value++
      if (action === 'restart') restartCooldown.reset(RESTART_COOLDOWN_SECONDS)
      options.onChange?.(instance.value)
      return true
    } catch (err) {
      errorCode.value = err instanceof ApiError ? err.code : 'network'
      errorMessage.value = null
      return false
    } finally {
      pendingAction.value = null
    }
  }

  /**
   * Stops one of the team's running instances, then starts this lab. `stopSlug` is the lab
   * the team picked; without it the most recently started instance goes.
   */
  async function replaceRunning(stopSlug?: string): Promise<boolean> {
    const running = limitRunning.value ?? []
    const victim = stopSlug ? running.find((lab) => lab.labSlug === stopSlug) : running[0]
    if (!victim || pendingAction.value) return false
    pendingAction.value = 'start'
    errorMessage.value = null
    errorCode.value = null
    try {
      const stopped = await useServices().instances.run('stop', victim.labSlug)
      if (!stopped.ok) {
        errorCode.value = stopped.error ?? 'error'
        errorMessage.value = stopped.message ?? null
        return false
      }
    } catch (err) {
      errorCode.value = err instanceof ApiError ? err.code : 'network'
      return false
    } finally {
      pendingAction.value = null
      limitRunning.value = null
    }
    return run('start')
  }

  return {
    instance,
    status,
    limitRunning,
    replaceRunning,
    dismissLimit: () => {
      limitRunning.value = null
    },
    pendingAction,
    errorMessage,
    errorCode,
    remaining: countdown.remaining,
    expired,
    nearExpiry,
    restartCooldownLeft,
    canStart,
    canExtend,
    canRestart,
    canStop,
    url,
    start: () => run('start'),
    extend: () => run('extend'),
    restart: () => run('restart'),
    stop: () => run('stop'),
    clearError: () => {
      errorMessage.value = null
      errorCode.value = null
    },
  }
}
