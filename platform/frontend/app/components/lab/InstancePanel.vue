<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Instance } from '~/graphql/types'
import InstanceLimitDialog from './InstanceLimitDialog.vue'
import { useInstanceControl } from '~/composables/useInstanceControl'
import { formatDuration } from '~/utils/time'
import { safeHttpUrl } from '~/utils/url'

const props = defineProps<{
  labSlug: string
  /** Shown in the instance-limit dialog. */
  labTitle?: string
  instance: Instance | null | undefined
  lifetimeMinutes: number
  syncKey?: unknown
  disabled?: boolean
  /** A facilitator's test instance, not a team's. */
  testing?: boolean
}>()
const emit = defineEmits<{ changed: [instance: Instance] }>()
const { t, te } = useI18n()

const control = useInstanceControl(
  () => props.labSlug,
  () => props.instance,
  {
    syncKey: () => props.syncKey,
    onChange: (instance) => emit('changed', instance),
  },
)

const {
  status,
  pendingAction,
  remaining,
  nearExpiry,
  restartCooldownLeft,
  canStart,
  canExtend,
  canRestart,
  canStop,
} = control

const link = computed(() => safeHttpUrl(control.url.value))
const timeLeft = computed(() => formatDuration(remaining.value))

const statusPill = computed(() => {
  switch (status.value) {
    case 'running':
      return { cls: 'pill--done', label: t('instance.status.running') }
    case 'starting':
      return { cls: 'pill--accent', label: t('instance.status.starting') }
    case 'busy':
      return { cls: 'pill--accent', label: t(`instance.pending.${pendingAction.value}`) }
    default:
      return { cls: 'pill--neutral', label: t('instance.status.stopped') }
  }
})

// The team already runs as many instances as allowed: offer to stop one of them.
const limitRunning = computed(() => control.limitRunning.value ?? [])
const limitOpen = computed({
  get: () => limitRunning.value.length > 0,
  set: (open) => {
    if (!open) control.dismissLimit()
  },
})

const error = computed(() => {
  const code = control.errorCode.value
  if (!code) return null
  if (control.errorMessage.value) return control.errorMessage.value
  const key = `instance.errors.${code}`
  return te(key) ? t(key) : t('errors.generic')
})
</script>

<template>
  <section class="ctf-card instance-panel" data-test="instance-panel" :data-status="status">
    <div class="d-flex align-center mb-3">
      <span class="section-title">{{
        testing ? $t('instance.testTitle') : $t('instance.title')
      }}</span>
      <v-spacer />
      <span class="pill" :class="statusPill.cls" data-test="instance-status">
        {{ statusPill.label }}
      </span>
    </div>

    <v-alert
      v-if="error"
      type="error"
      class="mb-3"
      closable
      data-test="instance-error"
      @click:close="control.clearError()"
    >
      {{ error }}
    </v-alert>

    <template v-if="status === 'stopped' || pendingAction === 'start'">
      <p class="instance-panel__text mb-3">
        {{ $t('instance.stoppedText') }}
      </p>
      <v-btn
        variant="elevated"
        color="accent"
        prepend-icon="mdi-play"
        :loading="pendingAction === 'start'"
        :disabled="disabled || (!canStart && pendingAction !== 'start')"
        data-test="instance-start"
        @click="control.start()"
      >
        {{ $t('instance.start') }}
      </v-btn>
    </template>

    <template v-else>
      <div v-if="status === 'starting'" class="mb-3" data-test="instance-starting">
        <v-progress-linear indeterminate color="accent" height="4" rounded class="mb-2" />
        <span class="instance-panel__text">{{ $t('instance.startingText') }}</span>
      </div>

      <div v-if="link" class="instance-panel__link mb-3" data-test="instance-url">
        <v-icon size="18" icon="mdi-web" class="text-muted" />
        <a :href="link" target="_blank" rel="noopener noreferrer" class="mono">{{ link }}</a>
        <v-icon size="16" icon="mdi-open-in-new" class="text-muted" />
      </div>

      <div
        class="instance-panel__timer mb-3"
        :class="{ 'instance-panel__timer--warn': nearExpiry }"
        data-test="instance-countdown"
      >
        <v-icon size="18" icon="mdi-timer-sand" />
        <span>{{ $t('instance.expiresIn', { time: timeLeft }) }}</span>
        <span v-if="nearExpiry" class="instance-panel__warn-text">
          {{ $t('instance.expiryWarning') }}
        </span>
      </div>

      <div class="d-flex flex-wrap instance-panel__actions">
        <v-btn
          variant="outlined"
          color="grey-darken-3"
          prepend-icon="mdi-timer-plus-outline"
          :loading="pendingAction === 'extend'"
          :disabled="disabled || !canExtend"
          data-test="instance-extend"
          @click="control.extend()"
        >
          {{ $t('instance.extend') }}
        </v-btn>
        <v-btn
          variant="outlined"
          color="grey-darken-3"
          prepend-icon="mdi-restart"
          :loading="pendingAction === 'restart'"
          :disabled="disabled || !canRestart"
          data-test="instance-restart"
          @click="control.restart()"
        >
          {{
            restartCooldownLeft > 0
              ? $t('instance.restartCooldown', { seconds: restartCooldownLeft })
              : $t('instance.restart')
          }}
        </v-btn>
        <v-btn
          variant="outlined"
          color="error"
          prepend-icon="mdi-stop"
          :loading="pendingAction === 'stop'"
          :disabled="disabled || !canStop"
          data-test="instance-stop"
          @click="control.stop()"
        >
          {{ $t('instance.stop') }}
        </v-btn>
      </div>
    </template>
    <InstanceLimitDialog
      v-if="limitRunning.length"
      v-model="limitOpen"
      :running="limitRunning"
      :start-title="labTitle || labSlug"
      :loading="status === 'busy'"
      @confirm="control.replaceRunning($event)"
    />
  </section>
</template>

<style scoped>
.instance-panel__text {
  font-size: 13px;
  color: var(--text-secondary);
}

.instance-panel__link {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  background: var(--bg-canvas);
  border: 1px solid var(--border-subtle);
  border-radius: 8px;
  min-width: 0;
}

.instance-panel__link a {
  color: var(--accent-active);
  font-size: 13px;
  font-weight: 500;
  overflow-wrap: anywhere;
}

.instance-panel__timer {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  font-size: 13px;
  font-weight: 600;
  color: var(--text-secondary);
  font-variant-numeric: tabular-nums;
}

.instance-panel__timer--warn {
  color: #b45309;
}

.instance-panel__warn-text {
  font-weight: 500;
}

.instance-panel__actions {
  gap: 8px;
}
</style>
