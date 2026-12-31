<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import DateTimeInput from '~/components/common/DateTimeInput.vue'
import DurationInput from '~/components/control/DurationInput.vue'
import { useCountdown } from '~/composables/useCountdown'
import type { Event, EventAction } from '~/graphql/types'
import {
  formatDateTime,
  formatDuration,
  parseLocalInputValue,
  toLocalInputValue,
} from '~/utils/time'

const props = defineProps<{ event: Event; syncKey?: unknown; busy?: string | null }>()
const emit = defineEmits<{
  action: [action: EventAction, durationMinutes?: number, startAt?: string]
}>()
const { t } = useI18n()

// Lengths in minutes; 'none': no time limit; null: not a valid number.
const duration = ref<number | 'none' | null>(60)
// The API takes no duration for a session without a time limit.
const durationMinutes = computed(() =>
  typeof duration.value === 'number' ? duration.value : undefined,
)
// Time the facilitator adds to a running or paused session, or reopens an ended one for.
const extendBy = ref<number | 'none' | null>(10)
const active = computed(() => props.event.state === 'RUNNING' || props.event.state === 'PAUSED')
const noLimit = computed(() => active.value && props.event.remainingSeconds == null)
// The picker works in the facilitator's local time; the API gets the instant as ISO (UTC).
const MINUTE_STEP = 5
const stepMs = MINUTE_STEP * 60_000
// Default: ten minutes from now, on the picker's five-minute grid.
const startAt = ref(
  toLocalInputValue(new Date(Math.ceil((Date.now() + 10 * 60_000) / stepMs) * stepMs)),
)
const today = new Date()

const startsIn = useCountdown(() => props.event.startsInSeconds ?? null, {
  syncKey: () => props.syncKey,
})
const scheduled = computed(
  () => props.event.state === 'PENDING' && props.event.startsInSeconds != null,
)
const startAtDate = computed(() => {
  const date = parseLocalInputValue(startAt.value)
  return date && date.getTime() > Date.now() ? date : null
})
const startAtError = computed(() => (startAtDate.value ? '' : t('control.session.startAtInvalid')))

const countdown = useCountdown(() => props.event.remainingSeconds ?? null, {
  running: () => props.event.state === 'RUNNING',
  syncKey: () => props.syncKey,
})

const state = computed(() => props.event.state)

// The backend starts a session only from PENDING; an ended session is reset first.
const canStart = computed(() => state.value === 'PENDING')
const pill = computed(() => {
  switch (state.value) {
    case 'RUNNING':
      return 'pill--done'
    case 'PAUSED':
      return 'pill--amber'
    case 'ENDED':
      return 'pill--neutral'
    default:
      return 'pill--accent'
  }
})
const isBusy = (action: EventAction) => props.busy === `event:${action}`
const anyBusy = computed(() => !!props.busy?.startsWith('event:'))
</script>

<template>
  <div class="ctf-card session-card" data-test="session-card" :data-state="state">
    <div class="d-flex align-center mb-3" style="gap: 8px">
      <span class="metric-label">{{ $t('control.session.title') }}</span>
      <v-spacer />
      <span class="pill" :class="pill" data-test="session-state">
        {{ $t(`labs.eventState.${state}`) }}
      </span>
      <span v-if="event.frozen" class="pill pill--neutral" data-test="session-frozen">
        <v-icon size="14" icon="mdi-snowflake" />
        {{ $t('control.session.frozen') }}
      </span>
    </div>

    <div class="metric-value mb-1" data-test="session-remaining">
      {{
        noLimit ? $t('session.noLimit') : active ? formatDuration(countdown.remaining.value) : '—'
      }}
    </div>
    <div v-if="scheduled" class="session-card__scheduled mb-2" data-test="session-scheduled">
      <v-icon size="16" icon="mdi-timer-play-outline" />
      <span>
        {{
          $t('control.session.startsIn', {
            at: formatDateTime(event.startsAt) ?? '',
            time: formatDuration(startsIn.remaining.value),
          })
        }}
      </span>
      <v-btn
        variant="text"
        size="small"
        :disabled="anyBusy"
        :loading="isBusy('UNSCHEDULE')"
        data-test="session-unschedule"
        @click="emit('action', 'UNSCHEDULE')"
      >
        {{ $t('control.session.cancelSchedule') }}
      </v-btn>
    </div>
    <div class="session-card__caption mb-4">
      {{ $t('control.session.teams', { count: event.registeredTeams }, event.registeredTeams) }}
    </div>

    <div v-if="canStart" class="d-flex align-start flex-wrap" style="gap: 8px">
      <DurationInput
        v-model="duration"
        :label="$t('control.session.duration')"
        :initial="60"
        allow-none
        name="session-duration"
      />
      <v-btn
        variant="elevated"
        color="success"
        height="40"
        prepend-icon="mdi-play"
        :disabled="duration === null || anyBusy"
        :loading="isBusy('START')"
        data-test="session-start"
        @click="emit('action', 'START', durationMinutes)"
      >
        {{ $t('control.session.start') }}
      </v-btn>
    </div>

    <div v-if="canStart" class="d-flex align-start flex-wrap" style="gap: 8px">
      <DateTimeInput
        v-model="startAt"
        :min="today"
        :minute-step="MINUTE_STEP"
        :label="$t('control.session.startAt')"
        :error-messages="startAtError"
        style="max-width: 260px"
        data-test="session-start-at"
      />
      <v-btn
        variant="outlined"
        color="grey-darken-3"
        height="40"
        prepend-icon="mdi-timer-play-outline"
        :disabled="duration === null || startAtDate === null || anyBusy"
        :loading="isBusy('SCHEDULE')"
        data-test="session-schedule"
        @click="
          startAtDate !== null &&
          emit('action', 'SCHEDULE', durationMinutes, startAtDate.toISOString())
        "
      >
        {{ scheduled ? $t('control.session.reschedule') : $t('control.session.schedule') }}
      </v-btn>
    </div>

    <div v-if="active || state === 'ENDED'" class="d-flex align-start flex-wrap" style="gap: 8px">
      <DurationInput
        v-model="extendBy"
        :label="noLimit ? $t('control.session.limit') : $t('control.session.extendBy')"
        :initial="10"
        name="session-extend-by"
      />
      <v-btn
        variant="outlined"
        color="grey-darken-3"
        height="40"
        prepend-icon="mdi-timer-plus-outline"
        :disabled="extendBy === null || anyBusy"
        :loading="isBusy('EXTEND')"
        data-test="session-extend"
        @click="typeof extendBy === 'number' && emit('action', 'EXTEND', extendBy)"
      >
        {{ noLimit ? $t('control.session.setLimit') : $t('control.session.extend') }}
      </v-btn>
      <v-btn
        v-if="active && !noLimit"
        variant="outlined"
        color="grey-darken-3"
        height="40"
        class="mb-4"
        prepend-icon="mdi-infinity"
        :disabled="anyBusy"
        :loading="isBusy('NO_LIMIT')"
        data-test="session-no-limit"
        @click="emit('action', 'NO_LIMIT')"
      >
        {{ $t('control.session.removeLimit') }}
      </v-btn>
    </div>

    <div class="d-flex flex-wrap mt-1" style="gap: 8px">
      <v-btn
        v-if="state === 'RUNNING'"
        variant="outlined"
        color="grey-darken-3"
        prepend-icon="mdi-pause"
        :disabled="anyBusy"
        :loading="isBusy('PAUSE')"
        data-test="session-pause"
        @click="emit('action', 'PAUSE')"
      >
        {{ $t('control.session.pause') }}
      </v-btn>
      <v-btn
        v-if="state === 'PAUSED'"
        variant="elevated"
        color="success"
        prepend-icon="mdi-play"
        :disabled="anyBusy"
        :loading="isBusy('RESUME')"
        data-test="session-resume"
        @click="emit('action', 'RESUME')"
      >
        {{ $t('control.session.resume') }}
      </v-btn>
      <v-btn
        v-if="state === 'RUNNING' || state === 'PAUSED'"
        variant="outlined"
        color="grey-darken-3"
        prepend-icon="mdi-stop"
        :disabled="anyBusy"
        :loading="isBusy('END')"
        data-test="session-end"
        @click="emit('action', 'END')"
      >
        {{ $t('control.session.end') }}
      </v-btn>
      <v-spacer />
      <v-btn
        variant="outlined"
        color="error"
        prepend-icon="mdi-delete-sweep-outline"
        :disabled="anyBusy"
        :loading="isBusy('RESET')"
        data-test="session-reset"
        @click="emit('action', 'RESET')"
      >
        {{ $t('control.session.reset') }}
      </v-btn>
    </div>
  </div>
</template>

<style scoped>
.session-card {
  height: 100%;
}

.session-card__caption {
  font-size: 12px;
  font-weight: 500;
  color: var(--text-muted);
}

.session-card__scheduled {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  font-weight: 600;
  color: var(--accent-active);
  font-variant-numeric: tabular-nums;
}

.metric-value {
  font-variant-numeric: tabular-nums;
}
</style>
