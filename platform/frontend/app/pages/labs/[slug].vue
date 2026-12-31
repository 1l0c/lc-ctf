<script setup lang="ts">
import { computed, onMounted, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import DifficultyPill from '~/components/common/DifficultyPill.vue'
import EmptyState from '~/components/common/EmptyState.vue'
import FormatPill from '~/components/common/FormatPill.vue'
import MarkdownView from '~/components/common/MarkdownView.vue'
import InstancePanel from '~/components/lab/InstancePanel.vue'
import OpenSolution from '~/components/lab/OpenSolution.vue'
import SolutionCard from '~/components/lab/SolutionCard.vue'
import SolversCard from '~/components/lab/SolversCard.vue'
import SourceBrowser from '~/components/lab/SourceBrowser.vue'
import StageBlock from '~/components/lab/StageBlock.vue'
import { useLabPage } from '~/composables/useLabPage'
import { usePolling } from '~/composables/usePolling'
import { toolPath } from '~/utils/toolbox/registry'
import { useSession } from '~/composables/useSession'
import type { AnswerPayload } from '~/graphql/types'

const { t } = useI18n()
const route = useRoute()
const config = useRuntimeConfig()
const session = useSession()

const slug = computed(() => String(route.params.slug ?? ''))
const page = useLabPage(slug)
const { lab, notFound, error, fetchedAt } = page

useHead({ title: () => lab.value?.title ?? t('lab.title') })

const poller = usePolling(() => page.poll(), Number(config.public.pollIntervalMs) || 5000, {
  immediate: false,
})

onMounted(async () => {
  await page.load()
  poller.start()
})

watch(slug, async () => {
  page.lab.value = null
  await page.load()
})

const commitCount = computed(() => lab.value?.commits?.length ?? 0)
const advisoryCount = computed(() => lab.value?.advisories?.length ?? 0)

const noTeam = computed(() => !session.team.value)
/** A facilitator without a team runs test instances, whatever the state of the session or lab. */
const testing = computed(() => noTeam.value && session.isStaff.value)
const eventOpen = computed(() => session.event.value?.state === 'RUNNING')
/** Frozen while the session goes on; after the end the lists are final. */
const leaderboardFrozen = computed(
  () => !!session.event.value?.frozen && session.event.value.state !== 'ENDED',
)
const progress = computed(() =>
  lab.value && lab.value.tasksTotal > 0
    ? Math.round((lab.value.tasksDone / lab.value.tasksTotal) * 100)
    : 0,
)

function onAnswered(payload: AnswerPayload) {
  if (payload.lab) page.applyState(payload.lab)
  if (payload.correct) void session.refresh().catch(() => undefined)
}

/** A hint or the solution was taken: the lab and the team's score changed. */
function onPointsSpent() {
  void page.poll().catch(() => undefined)
  void session.refresh().catch(() => undefined)
}
</script>

<template>
  <div class="page-container page-container--wide">
    <NuxtLink to="/" class="back-link mb-4" data-test="back-link">
      <v-icon size="16" icon="mdi-arrow-left" />
      {{ $t('lab.back') }}
    </NuxtLink>

    <div v-if="!lab && !notFound && !error">
      <v-skeleton-loader type="heading, paragraph" class="mb-4 ctf-card" />
      <v-row>
        <v-col cols="12" lg="8"><v-skeleton-loader type="article" class="ctf-card" /></v-col>
        <v-col cols="12" lg="4"><v-skeleton-loader type="article" class="ctf-card" /></v-col>
      </v-row>
    </div>

    <EmptyState
      v-else-if="notFound"
      icon="mdi-flask-off-outline"
      :title="$t('lab.notFoundTitle')"
      :text="$t('lab.notFoundText')"
      data-test="lab-not-found"
    />

    <EmptyState
      v-else-if="!lab && error"
      icon="mdi-cloud-alert-outline"
      :title="$t('lab.loadErrorTitle')"
      :text="$t('lab.loadErrorText')"
    >
      <v-btn variant="outlined" color="grey-darken-3" @click="page.load()">
        {{ $t('common.retry') }}
      </v-btn>
    </EmptyState>

    <template v-else-if="lab">
      <header class="lab-header mb-6">
        <div class="d-flex align-center flex-wrap lab-header__pills mb-2">
          <FormatPill :format="lab.format" />
          <DifficultyPill :difficulty="lab.difficulty" />
          <span class="pill pill--neutral">{{ lab.category }}</span>
        </div>
        <div class="d-flex align-end flex-wrap lab-header__row">
          <div class="lab-header__title-block">
            <h1 class="page-title">{{ lab.title }}</h1>
            <p v-if="lab.tag" class="page-subtitle mt-1">{{ lab.tag }}</p>
          </div>
          <v-spacer />
          <div class="lab-header__score" data-test="lab-score">
            <div class="metric-label">{{ $t('lab.yourPoints') }}</div>
            <div class="lab-header__points">{{ lab.teamPoints }}</div>
            <div class="lab-header__progress">
              <v-progress-linear
                :model-value="progress"
                height="6"
                rounded
                color="accent"
                bg-color="#e2e8f0"
                bg-opacity="1"
              />
              <span>{{ $t('labs.tasks', { done: lab.tasksDone, total: lab.tasksTotal }) }}</span>
            </div>
          </div>
        </div>
      </header>

      <v-alert v-if="testing" type="info" class="mb-4" data-test="facilitator-testing">
        {{ $t('lab.testing') }}
      </v-alert>
      <v-alert v-else-if="noTeam" type="info" class="mb-4">{{ $t('lab.noTeam') }}</v-alert>
      <v-alert v-else-if="!eventOpen" type="warning" class="mb-4" data-test="event-closed">
        {{ $t('lab.eventClosed') }}
      </v-alert>

      <v-alert v-if="lab.solutionOpened" type="warning" class="mb-4" data-test="solution-opened">
        {{ $t('lab.openSolution.opened') }}
      </v-alert>

      <v-row>
        <v-col cols="12" lg="8" class="d-flex flex-column lab-col">
          <section class="ctf-card" data-test="lab-description">
            <div class="section-title mb-3">{{ $t('lab.description') }}</div>
            <MarkdownView :source="lab.description" />
          </section>
          <section v-if="commitCount || advisoryCount" class="ctf-card" data-test="lab-material">
            <div class="section-title mb-3">{{ $t('lab.material.title') }}</div>
            <div class="d-flex flex-wrap" style="gap: 8px">
              <v-btn
                v-if="commitCount"
                variant="outlined"
                color="grey-darken-3"
                prepend-icon="mdi-source-commit"
                :to="toolPath('commit-viewer', { lab: lab.slug })"
                data-test="lab-commits-link"
              >
                {{ $t('lab.material.commits', { count: commitCount }) }}
              </v-btn>
              <v-btn
                v-if="advisoryCount"
                variant="outlined"
                color="grey-darken-3"
                prepend-icon="mdi-shield-alert-outline"
                :to="toolPath('advisory-viewer', { lab: lab.slug })"
                data-test="lab-advisories-link"
              >
                {{ $t('lab.material.advisories', { count: advisoryCount }) }}
              </v-btn>
            </div>
          </section>
          <SourceBrowser :files="lab.sourceFiles" />
          <SolutionCard v-if="lab.solution" :lab="lab" />
          <OpenSolution v-else-if="lab.canOpenSolution" :lab="lab" @opened="onPointsSpent" />
        </v-col>

        <v-col cols="12" lg="4" class="d-flex flex-column lab-col">
          <InstancePanel
            :lab-slug="lab.slug"
            :lab-title="lab.title"
            :instance="lab.instance"
            :lifetime-minutes="lab.lifetimeMinutes"
            :sync-key="fetchedAt"
            :testing="testing"
            :disabled="noTeam && !testing"
          />
          <StageBlock
            v-for="(stage, i) in lab.stages"
            :key="stage.key"
            :stage="stage"
            :format="lab.format"
            :index="i"
            :sync-key="fetchedAt"
            :disabled="noTeam"
            @answered="onAnswered"
            @hint-taken="onPointsSpent"
          />
          <SolversCard :solvers="lab.solvers ?? []" :frozen="leaderboardFrozen" />
        </v-col>
      </v-row>
    </template>
  </div>
</template>

<style scoped>
.back-link {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 13px;
  font-weight: 600;
  color: var(--accent-active);
  text-decoration: none;
}

.back-link:hover {
  text-decoration: underline;
}

.lab-header__pills {
  gap: 8px;
}

.lab-header__row {
  gap: 16px;
}

.lab-header__score {
  min-width: 200px;
}

.lab-header__points {
  font-size: 32px;
  font-weight: 700;
  line-height: 1.1;
  color: var(--text-primary);
  font-variant-numeric: tabular-nums;
}

.lab-header__progress {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 4px;
  font-size: 12px;
  font-weight: 600;
  color: var(--text-secondary);
  white-space: nowrap;
}

.lab-col {
  gap: 16px;
}
</style>
