<script setup lang="ts">
import { computed, onMounted, ref, shallowRef, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import EmptyState from '~/components/common/EmptyState.vue'
import LabTile from '~/components/labs/LabTile.vue'
import MetricCard from '~/components/labs/MetricCard.vue'
import { useCountdown } from '~/composables/useCountdown'
import { usePolling } from '~/composables/usePolling'
import { useSession } from '~/composables/useSession'
import { useServices } from '~/services'
import type { LabSummary } from '~/services/labs.service'
import { groupByCategory, isLabSolved } from '~/utils/labs'
import { formatDateTime, formatDuration } from '~/utils/time'

const { t } = useI18n()
useHead({ title: () => t('labs.title') })

const config = useRuntimeConfig()
const session = useSession()
const { event, team, isStaff } = session

const labs = shallowRef<LabSummary[] | null>(null)
const loadFailed = ref(false)

const poller = usePolling(
  async () => {
    try {
      labs.value = await useServices().labs.getLabs()
      loadFailed.value = false
    } catch (err) {
      loadFailed.value = labs.value === null
      throw err
    }
  },
  Number(config.public.pollIntervalMs) || 5000,
)
onMounted(() => poller.start())

const timeLeft = useCountdown(() => event.value?.remainingSeconds ?? null, {
  running: () => event.value?.state === 'RUNNING',
  syncKey: () => session.fetchedAt.value,
})

// Shown on the waiting screen when the facilitator scheduled the start.
const startsIn = useCountdown(() => event.value?.startsInSeconds ?? null, {
  syncKey: () => session.fetchedAt.value,
})

// At zero the backend starts the session on its next read, so ask at once instead of waiting
// for the next poll.
watch(
  () => startsIn.expired.value,
  (expired) => {
    if (!expired) return
    void session
      .refresh()
      .then(() => poller.refresh())
      .catch(() => undefined)
  },
)

const groups = computed(() => groupByCategory(labs.value ?? []))
const solvedCount = computed(() => (labs.value ?? []).filter(isLabSolved).length)
const state = computed(() => event.value?.state ?? null)

// The team's own score stays live during the freeze; its rank does not.
const rankCaption = computed(() => {
  if (!event.value) return undefined
  if (event.value.frozen && state.value !== 'ENDED') return t('labs.metrics.rankFrozen')
  const teams = event.value.registeredTeams
  return t('labs.metrics.teams', { count: teams }, teams)
})

const metrics = computed(() => [
  {
    key: 'score',
    label: t('labs.metrics.score'),
    value: team.value ? team.value.score : '—',
    icon: 'mdi-star-four-points-outline',
  },
  {
    key: 'rank',
    label: t('labs.metrics.rank'),
    value: team.value?.rank ? `#${team.value.rank}` : '—',
    icon: 'mdi-podium',
    caption: rankCaption.value,
  },
  {
    key: 'solved',
    label: t('labs.metrics.solved'),
    value: labs.value?.length ? `${solvedCount.value} / ${labs.value.length}` : '—',
    icon: 'mdi-flag-checkered',
  },
  {
    key: 'time',
    label: t('labs.metrics.timeLeft'),
    value:
      state.value === 'RUNNING' || state.value === 'PAUSED'
        ? timeLeft.remaining.value === null
          ? t('session.noLimit')
          : formatDuration(timeLeft.remaining.value)
        : '—',
    icon: 'mdi-timer-outline',
    caption: state.value ? t(`labs.eventState.${state.value}`) : undefined,
  },
])
</script>

<template>
  <div class="page-container">
    <div class="mb-6">
      <h1 class="page-title">{{ $t('labs.title') }}</h1>
      <p class="page-subtitle mt-1">{{ $t('labs.subtitle') }}</p>
    </div>

    <v-row dense class="mb-4">
      <v-col v-for="metric in metrics" :key="metric.key" cols="6" md="3">
        <MetricCard
          :label="metric.label"
          :value="metric.value"
          :icon="metric.icon"
          :caption="metric.caption"
          :data-metric="metric.key"
        />
      </v-col>
    </v-row>

    <v-alert v-if="isStaff && !team" type="info" class="mb-4" data-test="staff-no-team">
      {{ $t('labs.staffNoTeam') }}
    </v-alert>
    <v-alert v-if="state === 'PAUSED'" type="warning" class="mb-4" data-test="paused-alert">
      {{ $t('labs.pausedAlert') }}
    </v-alert>
    <v-alert v-if="state === 'ENDED'" type="info" class="mb-4" data-test="ended-alert">
      {{ $t('labs.endedAlert') }}
    </v-alert>

    <div v-if="labs === null && !loadFailed">
      <v-row>
        <v-col v-for="n in 6" :key="n" cols="12" sm="6" lg="4">
          <v-skeleton-loader type="article" class="ctf-card" height="190" />
        </v-col>
      </v-row>
    </div>

    <EmptyState
      v-else-if="loadFailed"
      icon="mdi-cloud-alert-outline"
      :title="$t('labs.loadErrorTitle')"
      :text="$t('labs.loadErrorText')"
    >
      <v-btn variant="outlined" color="grey-darken-3" @click="poller.refresh()">
        {{ $t('common.retry') }}
      </v-btn>
    </EmptyState>

    <EmptyState
      v-else-if="!labs?.length && state === 'PENDING'"
      icon="mdi-timer-sand"
      :title="$t('labs.waitingTitle')"
      :text="
        startsIn.remaining.value != null ? $t('labs.waitingScheduledText') : $t('labs.waitingText')
      "
      data-test="waiting-state"
    >
      <div v-if="startsIn.remaining.value != null" class="start-countdown">
        <div class="metric-label">{{ $t('labs.startsIn') }}</div>
        <div class="start-countdown__time" data-test="start-countdown">
          {{ formatDuration(startsIn.remaining.value) }}
        </div>
        <div v-if="formatDateTime(event?.startsAt)" class="page-subtitle mt-1">
          {{ $t('labs.startsAt', { at: formatDateTime(event?.startsAt) }) }}
        </div>
      </div>
      <v-progress-circular v-else indeterminate size="20" width="2" color="accent" />
    </EmptyState>

    <EmptyState
      v-else-if="!labs?.length"
      icon="mdi-flask-empty-outline"
      :title="$t('labs.emptyTitle')"
      :text="$t('labs.emptyText')"
    />

    <template v-else>
      <section v-for="group in groups" :key="group.category" class="mb-6">
        <h2 class="category-header mb-3">{{ group.category }}</h2>
        <v-row>
          <v-col v-for="lab in group.labs" :key="lab.slug" cols="12" sm="6" lg="4">
            <LabTile :lab="lab" />
          </v-col>
        </v-row>
      </section>
    </template>
  </div>
</template>

<style scoped>
.start-countdown {
  text-align: center;
}

.start-countdown__time {
  font-size: 48px;
  font-weight: 700;
  line-height: 1.1;
  color: var(--accent-primary);
  font-variant-numeric: tabular-nums;
}
</style>
