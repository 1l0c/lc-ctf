<script setup lang="ts">
import { computed, onMounted, ref, shallowRef, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import ConfirmDialog from '~/components/common/ConfirmDialog.vue'
import EmptyState from '~/components/common/EmptyState.vue'
import ForeignFlagsTable from './ForeignFlagsTable.vue'
import FreezeCard from './FreezeCard.vue'
import InstancesTable from './InstancesTable.vue'
import LabsTable from './LabsTable.vue'
import SessionCard from './SessionCard.vue'
import StaffSignIn from './StaffSignIn.vue'
import TeamsTable from './TeamsTable.vue'
import WrongAnswersTable from './WrongAnswersTable.vue'
import { usePolling } from '~/composables/usePolling'
import { useSession } from '~/composables/useSession'
import type {
  BasicPayload,
  Control,
  ControlInstance,
  ControlTeam,
  EventAction,
  WrongAnswer,
} from '~/graphql/types'
import { useServices } from '~/services'
import { ApiError } from '~/services/api'
import type { LabPreset } from '~/services/control.service'
import { findControlSection, type ControlSectionKey } from '~/utils/controlSections'

const props = withDefaults(
  defineProps<{
    pollIntervalMs?: number
    /** The one section to show (its own page); every section when omitted. */
    section?: ControlSectionKey
  }>(),
  { pollIntervalMs: 5000, section: undefined },
)

const shows = (key: ControlSectionKey) => !props.section || props.section === key
const heading = computed(() => findControlSection(props.section ?? ''))
const { t, te } = useI18n()
const session = useSession()

/** The facilitator's Django admin, for anything this page does not cover. */
const ADMIN_URL = '/admin/'
const LIFETIME_MIN = 5
const LIFETIME_MAX = 240

const control = shallowRef<Control | null>(null)
/** loading -> ready | notStaff | error. notStaff also covers a session that expired. */
const status = ref<'loading' | 'ready' | 'notStaff' | 'error'>('loading')
const fetchedAt = ref(0)

const isNotStaffError = (err: unknown) => err instanceof ApiError && /not_staff/.test(err.message)

async function load(): Promise<void> {
  try {
    const result = await useServices().control.getControl()
    control.value = result
    status.value = result ? 'ready' : 'notStaff'
    fetchedAt.value = Date.now()
  } catch (err) {
    if (isNotStaffError(err)) {
      control.value = null
      status.value = 'notStaff'
      return
    }
    if (!control.value) status.value = 'error'
    throw err
  }
}

const poller = usePolling(load, props.pollIntervalMs)
onMounted(() => poller.start())

// ---------- actions ----------

const busy = ref<string | null>(null)
const feedback = ref<{ type: 'success' | 'error'; text: string } | null>(null)

function errorText(payload: Pick<BasicPayload, 'error' | 'message'>): string {
  if (payload.message) return payload.message
  const key = `control.errors.${payload.error}`
  return payload.error && te(key) ? t(key) : t('errors.generic')
}

/** Runs a staff mutation, shows its outcome, and reloads the page data on success. */
async function run(
  key: string,
  call: () => Promise<Pick<BasicPayload, 'ok' | 'error' | 'message'>>,
  successText: string,
): Promise<boolean> {
  if (busy.value) return false
  busy.value = key
  feedback.value = null
  try {
    const payload = await call()
    if (!payload.ok) {
      feedback.value = { type: 'error', text: errorText(payload) }
      if (payload.error === 'not_staff') status.value = 'notStaff'
      return false
    }
    feedback.value = { type: 'success', text: successText }
    await poller.refresh()
    return true
  } catch {
    feedback.value = { type: 'error', text: t('errors.network') }
    return false
  } finally {
    busy.value = null
  }
}

// ---------- confirmations ----------

interface PendingConfirm {
  title: string
  text: string
  confirmLabel: string
  color: string
  /** Shown as code under the text (an answer, a team name). */
  detail?: string
  /** The user must type this word to enable the confirm button. */
  typedWord?: string
  action: () => Promise<unknown>
}

const pending = shallowRef<PendingConfirm | null>(null)
const confirmOpen = ref(false)
const typed = ref('')
const confirmBlocked = computed(
  () => !!pending.value?.typedWord && typed.value.trim() !== pending.value.typedWord,
)

function ask(spec: PendingConfirm) {
  pending.value = spec
  typed.value = ''
  confirmOpen.value = true
}

async function onConfirm() {
  const spec = pending.value
  if (!spec || confirmBlocked.value) return
  await spec.action()
  confirmOpen.value = false
}

// ---------- session ----------

const sessionText: Record<EventAction, () => string> = {
  START: () => t('control.feedback.started'),
  SCHEDULE: () => t('control.feedback.scheduled'),
  UNSCHEDULE: () => t('control.feedback.unscheduled'),
  EXTEND: () => t('control.feedback.extended'),
  NO_LIMIT: () => t('control.feedback.noLimit'),
  PAUSE: () => t('control.feedback.paused'),
  RESUME: () => t('control.feedback.resumed'),
  END: () => t('control.feedback.ended'),
  RESET: () => t('control.feedback.reset'),
}

function eventAction(action: EventAction, durationMinutes?: number, startAt?: string) {
  return run(
    `event:${action}`,
    async () => {
      const control = useServices().control
      const payload =
        action === 'SCHEDULE'
          ? await control.eventAction(action, durationMinutes ?? null, startAt ?? null)
          : await control.eventAction(action, durationMinutes ?? null)
      if (payload.ok) void session.refresh().catch(() => undefined)
      return payload
    },
    sessionText[action](),
  )
}

function onSessionAction(action: EventAction, durationMinutes?: number, startAt?: string) {
  if (action === 'END') {
    ask({
      title: t('control.session.endTitle'),
      text: t('control.session.endText'),
      confirmLabel: t('control.session.endConfirm'),
      color: 'accent',
      action: () => eventAction('END'),
    })
  } else if (action === 'RESET') {
    ask({
      title: t('control.session.resetTitle'),
      text: t('control.session.resetText'),
      confirmLabel: t('control.session.resetConfirm'),
      color: 'error',
      typedWord: t('control.session.resetWord'),
      action: () => eventAction('RESET'),
    })
  } else if (action === 'NO_LIMIT' && control.value?.event.frozen) {
    // Without a time limit there is no freeze: the hidden scores show again.
    ask({
      title: t('control.freeze.revealTitle'),
      text: t('control.freeze.revealText'),
      confirmLabel: t('control.session.removeLimit'),
      color: 'accent',
      action: () => eventAction('NO_LIMIT'),
    })
  } else {
    void eventAction(action, durationMinutes, startAt)
  }
}

// ---------- labs ----------

function patchLab(slug: string, patch: Partial<Control['labs'][number]>) {
  if (!control.value) return
  control.value = {
    ...control.value,
    labs: control.value.labs.map((lab) => (lab.slug === slug ? { ...lab, ...patch } : lab)),
  }
}

/**
 * Bumped when a switch action fails: the switches are controlled by the server data, but the
 * browser has already flipped the checkbox, so the table is re-rendered to show the real state.
 */
const labsRevision = ref(0)

async function setEnabled(slug: string, enabled: boolean) {
  const done = await run(
    `enabled:${slug}`,
    () => useServices().control.setLabEnabled(slug, enabled),
    enabled ? t('control.feedback.labOpened', { slug }) : t('control.feedback.labClosed', { slug }),
  )
  if (done) patchLab(slug, { enabled })
  else labsRevision.value++
}

async function setRevealed(slug: string, revealed: boolean) {
  const done = await run(
    `revealed:${slug}`,
    () => useServices().control.setSolutionRevealed(slug, revealed),
    revealed
      ? t('control.feedback.solutionShown', { slug })
      : t('control.feedback.solutionHidden', { slug }),
  )
  if (done) patchLab(slug, { solutionRevealed: revealed })
  else labsRevision.value++
}

async function setSolutionsOnDemand(enabled: boolean) {
  const done = await run(
    'solutionsOnDemand',
    () => useServices().control.setSolutionsOnDemand(enabled),
    enabled ? t('control.feedback.onDemandOn') : t('control.feedback.onDemandOff'),
  )
  if (!done) labsRevision.value++
}

function applyPreset(preset: LabPreset) {
  void run(
    `preset:${preset}`,
    () => useServices().control.applyLabPreset(preset),
    t('control.feedback.preset'),
  )
}

// ---------- default lifetime ----------

const lifetime = ref('')
watch(
  () => control.value?.defaultLifetimeMinutes,
  (value, previous) => {
    // Fill the field from the server, but do not overwrite what the facilitator is typing.
    if (value != null && (lifetime.value === '' || lifetime.value === String(previous))) {
      lifetime.value = String(value)
    }
  },
)
const lifetimeMinutes = computed(() => {
  const value = Number(lifetime.value)
  return Number.isInteger(value) && value >= LIFETIME_MIN && value <= LIFETIME_MAX ? value : null
})
const lifetimeRules = [
  () =>
    lifetimeMinutes.value !== null ||
    t('control.lifetime.invalid', { min: LIFETIME_MIN, max: LIFETIME_MAX }),
]

function saveLifetime() {
  const minutes = lifetimeMinutes.value
  if (minutes === null) return
  void run(
    'lifetime',
    () => useServices().control.setDefaultLifetime(minutes),
    t('control.feedback.lifetime', { minutes }),
  )
}

// ---------- instances per team ----------

const INSTANCES_MIN = 1
const INSTANCES_MAX = 10
const maxInstances = ref('')
watch(
  () => control.value?.maxInstances,
  (value, previous) => {
    // Fill the field from the server, but do not overwrite what the facilitator is typing.
    if (value != null && (maxInstances.value === '' || maxInstances.value === String(previous))) {
      maxInstances.value = String(value)
    }
  },
)
const maxInstancesCount = computed(() => {
  const value = Number(maxInstances.value)
  return Number.isInteger(value) && value >= INSTANCES_MIN && value <= INSTANCES_MAX ? value : null
})
const maxInstancesRules = [
  () =>
    maxInstancesCount.value !== null ||
    t('control.lifetime.invalid', { min: INSTANCES_MIN, max: INSTANCES_MAX }),
]

function saveMaxInstances() {
  const count = maxInstancesCount.value
  if (count === null) return
  void run(
    'maxInstances',
    () => useServices().control.setMaxInstances(count),
    t('control.feedback.maxInstances', { count }, count),
  )
}

// ---------- leaderboard freeze ----------

function saveFreeze(percent: number | null) {
  const save = () =>
    run(
      'freeze',
      async () => {
        const payload = await useServices().control.setLeaderboardFreeze(percent)
        if (payload.ok) void session.refresh().catch(() => undefined)
        return payload
      },
      percent === null
        ? t('control.feedback.freezeOff')
        : t('control.feedback.freeze', { percent }),
    )
  const { event, freezePercent } = control.value!
  // Loosening the rule while the leaderboard is frozen shows the hidden scores to everyone.
  const reveals =
    event.frozen && event.state !== 'ENDED' && (percent === null || percent > (freezePercent ?? 0))
  if (!reveals) return void save()
  ask({
    title: t('control.freeze.revealTitle'),
    text: t('control.freeze.revealText'),
    confirmLabel: t('control.freeze.revealConfirm'),
    color: 'accent',
    action: save,
  })
}

// ---------- teams, instances, answers ----------

function deleteTeam(team: ControlTeam) {
  ask({
    title: t('control.teams.deleteTitle'),
    text: t('control.teams.deleteText'),
    detail: team.name,
    confirmLabel: t('control.teams.deleteConfirm'),
    color: 'error',
    action: () =>
      run(
        `team:${team.id}`,
        () => useServices().control.deleteTeam(team.id),
        t('control.feedback.teamDeleted'),
      ),
  })
}

function stopInstance(instance: ControlInstance) {
  void run(
    `instance:${instance.labSlug}:${instance.teamId}`,
    () => useServices().control.stopTeamInstance(instance.labSlug, instance.teamId),
    t('control.feedback.instanceStopped', { slug: instance.labSlug }),
  )
}

function acceptAnswer(answer: WrongAnswer) {
  ask({
    title: t('control.wrong.acceptTitle'),
    text: t('control.wrong.acceptText', { count: answer.count }, answer.count),
    detail: answer.answer,
    confirmLabel: t('control.wrong.acceptConfirm'),
    color: 'success',
    action: () =>
      run(
        `accept:${answer.taskId}:${answer.answer}`,
        () => useServices().control.acceptAnswer(answer.taskId, answer.answer),
        t('control.feedback.accepted'),
      ),
  })
}
</script>

<template>
  <div class="page-container" data-test="control-page" :data-status="status">
    <div class="d-flex align-center flex-wrap mb-6" style="gap: 12px">
      <div>
        <h1 class="page-title">{{ heading ? $t(heading.title) : $t('control.title') }}</h1>
        <p class="page-subtitle mt-1">{{ $t('control.subtitle') }}</p>
      </div>
      <v-spacer />
      <v-btn
        v-if="status === 'ready'"
        variant="outlined"
        color="grey-darken-3"
        :href="ADMIN_URL"
        target="_blank"
        rel="noopener"
        append-icon="mdi-open-in-new"
        data-test="admin-link"
      >
        {{ $t('control.admin') }}
      </v-btn>
    </div>

    <StaffSignIn v-if="status === 'notStaff'" />

    <div v-else-if="status === 'loading'">
      <v-skeleton-loader type="article" class="ctf-card mb-4" />
      <v-skeleton-loader type="table" class="table-card" />
    </div>

    <EmptyState
      v-else-if="status === 'error'"
      icon="mdi-cloud-alert-outline"
      :title="$t('control.loadErrorTitle')"
      :text="$t('control.loadErrorText')"
      data-test="control-error"
    >
      <v-btn variant="outlined" color="grey-darken-3" @click="poller.refresh()">
        {{ $t('common.retry') }}
      </v-btn>
    </EmptyState>

    <template v-else-if="control">
      <div v-if="feedback" class="control-feedback">
        <v-alert
          :type="feedback.type"
          closable
          class="mb-4"
          data-test="control-feedback"
          :data-type="feedback.type"
          @click:close="feedback = null"
        >
          {{ feedback.text }}
        </v-alert>
      </div>

      <v-row v-if="shows('session')" class="mb-2">
        <v-col cols="12" md="7">
          <SessionCard
            :event="control.event"
            :sync-key="fetchedAt"
            :busy="busy"
            @action="onSessionAction"
          />
        </v-col>
        <v-col cols="12" md="5" class="d-flex flex-column" style="gap: 16px">
          <FreezeCard
            :event="control.event"
            :percent="control.freezePercent ?? null"
            :sync-key="fetchedAt"
            :busy="busy"
            @save="saveFreeze"
          />
          <form class="ctf-card" data-test="max-instances-card" @submit.prevent="saveMaxInstances">
            <div class="metric-label mb-3">{{ $t('control.instanceLimit.title') }}</div>
            <div class="metric-value mb-1" data-test="max-instances-current">
              {{ control.maxInstances }}
            </div>
            <p class="lifetime__help mb-4">{{ $t('control.instanceLimit.help') }}</p>
            <div class="d-flex align-start flex-wrap" style="gap: 8px">
              <v-text-field
                v-model="maxInstances"
                type="number"
                :min="INSTANCES_MIN"
                :max="INSTANCES_MAX"
                :label="$t('control.instanceLimit.label')"
                :rules="maxInstancesRules"
                style="max-width: 200px"
                data-test="max-instances-input"
              />
              <v-btn
                type="submit"
                variant="elevated"
                color="accent"
                height="40"
                :disabled="maxInstancesCount === null || !!busy"
                :loading="busy === 'maxInstances'"
                data-test="max-instances-save"
              >
                {{ $t('control.lifetime.save') }}
              </v-btn>
            </div>
          </form>
          <form class="ctf-card" data-test="lifetime-card" @submit.prevent="saveLifetime">
            <div class="metric-label mb-3">{{ $t('control.lifetime.title') }}</div>
            <div class="metric-value mb-1" data-test="lifetime-current">
              {{ $t('control.lifetime.minutes', { minutes: control.defaultLifetimeMinutes }) }}
            </div>
            <p class="lifetime__help mb-4">{{ $t('control.lifetime.help') }}</p>
            <div class="d-flex align-start flex-wrap" style="gap: 8px">
              <v-text-field
                v-model="lifetime"
                type="number"
                :min="LIFETIME_MIN"
                :max="LIFETIME_MAX"
                :label="$t('control.lifetime.label')"
                :rules="lifetimeRules"
                style="max-width: 200px"
                data-test="lifetime-input"
              />
              <v-btn
                type="submit"
                variant="elevated"
                color="accent"
                height="40"
                :disabled="lifetimeMinutes === null || !!busy"
                :loading="busy === 'lifetime'"
                data-test="lifetime-save"
              >
                {{ $t('control.lifetime.save') }}
              </v-btn>
            </div>
          </form>
        </v-col>
      </v-row>

      <section v-if="shows('labs')" class="ctf-card mb-6" data-test="on-demand-card">
        <div class="d-flex align-center" style="gap: 16px">
          <div style="flex: 1">
            <div class="section-title mb-1">{{ $t('control.onDemand.title') }}</div>
            <p class="lifetime__help">{{ $t('control.onDemand.help') }}</p>
          </div>
          <v-switch
            :key="labsRevision"
            :model-value="control.solutionsOnDemand"
            color="success"
            density="compact"
            hide-details
            inset
            style="flex: 0 0 auto"
            :disabled="!!busy"
            :aria-label="$t('control.onDemand.title')"
            data-test="on-demand-switch"
            @update:model-value="setSolutionsOnDemand(!!$event)"
          />
        </div>
      </section>
      <LabsTable
        v-if="shows('labs')"
        :key="labsRevision"
        class="mb-8"
        :labs="control.labs"
        :busy="busy"
        @enabled="setEnabled"
        @revealed="setRevealed"
        @preset="applyPreset"
      />
      <TeamsTable
        v-if="shows('teams')"
        class="mb-8"
        :teams="control.teams"
        :busy="busy"
        @delete="deleteTeam"
      />
      <InstancesTable
        v-if="shows('instances')"
        class="mb-8"
        :instances="control.instances"
        :sync-key="fetchedAt"
        :busy="busy"
        @stop="stopInstance"
      />
      <WrongAnswersTable
        v-if="shows('answers')"
        class="mb-8"
        :answers="control.wrongAnswers"
        :busy="busy"
        @accept="acceptAnswer"
      />
      <ForeignFlagsTable v-if="shows('flags')" :flags="control.foreignFlags" />
    </template>

    <ConfirmDialog
      v-if="pending"
      v-model="confirmOpen"
      :title="pending.title"
      :confirm-label="pending.confirmLabel"
      :confirm-color="pending.color"
      :loading="!!busy"
      :confirm-disabled="confirmBlocked"
      @confirm="onConfirm"
    >
      <p>{{ pending.text }}</p>
      <code v-if="pending.detail" class="confirm-detail mt-3" data-test="confirm-detail">{{
        pending.detail
      }}</code>
      <div v-if="pending.typedWord" class="mt-4">
        <v-text-field
          v-model="typed"
          :label="$t('control.session.typeToConfirm', { word: pending.typedWord })"
          autocomplete="off"
          spellcheck="false"
          hide-details
          data-test="confirm-typed"
        />
      </div>
    </ConfirmDialog>
  </div>
</template>

<style scoped>
.control-feedback {
  position: sticky;
  top: 64px;
  z-index: 2;
}

.lifetime__help {
  font-size: 12.5px;
  font-weight: 500;
  color: var(--text-muted);
}

.confirm-detail {
  display: block;
  max-height: 120px;
  overflow: auto;
  padding: 8px 12px;
  border-radius: 8px;
  background: var(--bg-subtle);
  border: 1px solid var(--border-subtle);
  font-size: 12.5px;
  color: var(--text-body);
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.metric-value {
  font-variant-numeric: tabular-nums;
}
</style>
