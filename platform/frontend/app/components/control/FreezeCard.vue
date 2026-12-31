<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useCountdown } from '~/composables/useCountdown'
import type { Event } from '~/graphql/types'
import { formatDuration } from '~/utils/time'

/** `percent`: the leaderboard freezes once this share of the session time is used; null: never. */
const props = defineProps<{
  event: Event
  percent: number | null
  syncKey?: unknown
  busy?: string | null
}>()
const emit = defineEmits<{ save: [percent: number | null] }>()
const { t } = useI18n()

const PERCENT_MIN = 1
const PERCENT_MAX = 99
const PERCENT_DEFAULT = 90

const enabled = ref(props.percent !== null)
const typed = ref(String(props.percent ?? PERCENT_DEFAULT))
watch(
  () => props.percent,
  (value) => {
    enabled.value = value !== null
    if (value !== null) typed.value = String(value)
  },
)

const parsed = computed(() => {
  const value = Number(typed.value)
  return Number.isInteger(value) && value >= PERCENT_MIN && value <= PERCENT_MAX ? value : null
})
const rules = [
  () =>
    parsed.value !== null || t('control.freeze.invalid', { min: PERCENT_MIN, max: PERCENT_MAX }),
]
const changed = computed(() => (enabled.value ? parsed.value : null) !== props.percent)
const canSave = computed(() => changed.value && (!enabled.value || parsed.value !== null))

const freezesIn = useCountdown(() => props.event.freezesInSeconds ?? null, {
  running: () => props.event.state === 'RUNNING',
  syncKey: () => props.syncKey,
})
const status = computed(() => {
  if (props.event.state === 'ENDED') return t('control.freeze.final')
  if (props.event.frozen) return t('control.freeze.now')
  if (freezesIn.remaining.value !== null)
    return t('control.freeze.in', { time: formatDuration(freezesIn.remaining.value) })
  const active = props.event.state === 'RUNNING' || props.event.state === 'PAUSED'
  if (props.percent !== null && active && props.event.remainingSeconds == null)
    return t('control.freeze.noLimit')
  return ''
})

function save() {
  if (canSave.value) emit('save', enabled.value ? parsed.value : null)
}
</script>

<template>
  <form class="ctf-card" data-test="freeze-card" @submit.prevent="save">
    <div class="d-flex align-center mb-3" style="gap: 8px">
      <span class="metric-label">{{ $t('control.freeze.title') }}</span>
      <v-spacer />
      <v-switch
        v-model="enabled"
        color="success"
        density="compact"
        hide-details
        inset
        :disabled="!!busy"
        :aria-label="$t('control.freeze.enabled')"
        class="freeze__switch"
        data-test="freeze-enabled"
      />
    </div>
    <div class="metric-value mb-1" data-test="freeze-current">
      {{ percent === null ? $t('control.freeze.off') : `${percent}%` }}
    </div>
    <p v-if="status" class="freeze__status mb-1" data-test="freeze-status">
      <v-icon size="16" icon="mdi-snowflake" />
      {{ status }}
    </p>
    <p class="freeze__help mb-4">{{ $t('control.freeze.help') }}</p>
    <div class="d-flex align-start flex-wrap" style="gap: 8px">
      <v-text-field
        v-if="enabled"
        v-model="typed"
        type="number"
        :min="PERCENT_MIN"
        :max="PERCENT_MAX"
        :label="$t('control.freeze.label')"
        :rules="rules"
        style="max-width: 200px"
        data-test="freeze-input"
      />
      <v-btn
        type="submit"
        variant="elevated"
        color="accent"
        height="40"
        :disabled="!canSave || !!busy"
        :loading="busy === 'freeze'"
        data-test="freeze-save"
      >
        {{ $t('control.lifetime.save') }}
      </v-btn>
    </div>
  </form>
</template>

<style scoped>
.freeze__switch {
  flex: 0 0 auto;
}

.freeze__switch :deep(.v-selection-control) {
  min-height: 24px;
}

.freeze__status {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  font-weight: 600;
  color: var(--accent-active);
  font-variant-numeric: tabular-nums;
}

.freeze__help {
  font-size: 12px;
  font-weight: 500;
  color: var(--text-muted);
}
</style>
