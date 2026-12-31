<script setup lang="ts">
import { computed } from 'vue'
import type { Event } from '~/graphql/types'
import { useCountdown } from '~/composables/useCountdown'
import { formatDuration } from '~/utils/time'

const props = defineProps<{ event: Event | null; syncKey?: unknown }>()

const countdown = useCountdown(() => props.event?.remainingSeconds ?? null, {
  running: () => props.event?.state === 'RUNNING',
  syncKey: () => props.syncKey,
})

const startsIn = useCountdown(() => props.event?.startsInSeconds ?? null, {
  syncKey: () => props.syncKey,
})

const state = computed(() => props.event?.state ?? null)
const time = computed(() => formatDuration(countdown.remaining.value))
const scheduled = computed(() => state.value === 'PENDING' && startsIn.remaining.value != null)
const noLimit = computed(
  () =>
    (state.value === 'RUNNING' || state.value === 'PAUSED') &&
    props.event?.remainingSeconds == null,
)
const low = computed(
  () =>
    state.value === 'RUNNING' &&
    countdown.remaining.value != null &&
    countdown.remaining.value <= 300,
)
</script>

<template>
  <span
    v-if="state"
    class="pill session-timer"
    :class="
      low ? 'pill--amber' : state === 'RUNNING' || scheduled ? 'pill--accent' : 'pill--neutral'
    "
    data-test="session-timer"
    :data-state="state"
  >
    <v-icon size="14" icon="mdi-timer-outline" />
    <template v-if="scheduled">
      {{ $t('session.startsIn', { time: formatDuration(startsIn.remaining.value) }) }}
    </template>
    <template v-else-if="state === 'PENDING'">{{ $t('session.pending') }}</template>
    <template v-else-if="noLimit">
      {{ state === 'PAUSED' ? $t('labs.eventState.PAUSED') : $t('session.noLimit') }}
    </template>
    <template v-else-if="state === 'RUNNING'">{{ $t('session.left', { time }) }}</template>
    <template v-else-if="state === 'PAUSED'">{{ $t('session.paused', { time }) }}</template>
    <template v-else>{{ $t('session.ended') }}</template>
  </span>
</template>

<style scoped>
.session-timer {
  height: 28px;
  padding: 0 12px;
  font-size: 12.5px;
  font-variant-numeric: tabular-nums;
}
</style>
