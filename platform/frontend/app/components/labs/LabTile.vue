<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink } from 'vue-router'
import type { LabSummary } from '~/services/labs.service'
import { isLabFinished, isLabSolved } from '~/utils/labs'
import DifficultyPill from '~/components/common/DifficultyPill.vue'
import FormatPill from '~/components/common/FormatPill.vue'

const props = defineProps<{ lab: LabSummary }>()

const solved = computed(() => isLabSolved(props.lab))
// Nothing left to do, but not everything right (a closed question or a wrong fix).
const finished = computed(() => isLabFinished(props.lab))
// The team's own instance of this lab is up (or starting).
const live = computed(() => !!props.lab.instance && props.lab.instance.state !== 'STOPPED')
// Teams that solved the lab. A chain is solved at its last stage, which nobody reaches
// without the earlier ones, so that stage's count is the chain's.
const solves = computed(() => props.lab.stages[props.lab.stages.length - 1]?.solves ?? null)
const progress = computed(() =>
  props.lab.tasksTotal > 0 ? Math.round((props.lab.tasksDone / props.lab.tasksTotal) * 100) : 0,
)
</script>

<template>
  <RouterLink
    :to="`/labs/${encodeURIComponent(lab.slug)}`"
    class="ctf-card lab-tile"
    :class="{ 'lab-tile--solved': solved }"
    data-test="lab-tile"
  >
    <div class="lab-tile__head">
      <div class="lab-tile__heading">
        <div class="lab-tile__title">
          <span
            v-if="live"
            class="lab-tile__live"
            role="img"
            :aria-label="$t('labs.instanceLive')"
            :title="$t('labs.instanceLive')"
            data-test="lab-live"
          />
          {{ lab.title }}
        </div>
        <div v-if="lab.tag" class="lab-tile__tag" data-test="lab-tag">{{ lab.tag }}</div>
      </div>
      <div class="lab-tile__score" data-test="lab-value">
        <span class="lab-tile__earned">{{ lab.teamPoints }}</span>
        <span class="lab-tile__total">{{ $t('labs.ofPoints', { total: lab.totalPoints }) }}</span>
      </div>
    </div>

    <div class="lab-tile__footer">
      <div class="d-flex align-center flex-wrap lab-tile__meta">
        <DifficultyPill :difficulty="lab.difficulty" />
        <FormatPill :format="lab.format" />
        <v-spacer />
        <span v-if="solved" class="pill pill--done" data-test="solved-badge">
          <v-icon size="14" icon="mdi-check" />
          {{ $t('labs.solved') }}
        </span>
        <span v-else-if="finished" class="pill pill--neutral" data-test="finished-badge">
          <v-icon size="14" icon="mdi-flag-checkered" />
          {{ $t('labs.finished') }}
        </span>
        <span v-else-if="solves !== null" class="lab-tile__solves" data-test="lab-solves">
          <v-icon size="14" icon="mdi-account-multiple-check-outline" />
          {{ $t('labs.solves', { count: solves }, solves) }}
        </span>
      </div>
      <div class="lab-tile__progress">
        <v-progress-linear
          :model-value="progress"
          height="6"
          rounded
          :color="solved ? 'success' : 'accent'"
          bg-color="#e2e8f0"
          bg-opacity="1"
          class="lab-tile__bar"
        />
        <span class="lab-tile__progress-count" data-test="lab-progress">
          {{ $t('labs.tasks', { done: lab.tasksDone, total: lab.tasksTotal }) }}
        </span>
      </div>
    </div>
  </RouterLink>
</template>

<style scoped>
.lab-tile {
  display: flex;
  flex-direction: column;
  gap: 20px;
  height: 100%;
  padding: 24px;
  text-decoration: none;
  color: inherit;
  transition:
    border-color 0.15s ease,
    box-shadow 0.15s ease;
}

.lab-tile:hover {
  border-color: var(--border-strong);
  box-shadow: 0 4px 12px rgba(15, 23, 42, 0.06);
}

.lab-tile:focus-visible {
  outline: 2px solid var(--accent-primary);
  outline-offset: 2px;
}

.lab-tile__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
}

.lab-tile__heading {
  min-width: 0;
}

.lab-tile__title {
  font-size: 16px;
  font-weight: 700;
  color: var(--text-primary);
  line-height: 1.3;
  overflow-wrap: anywhere;
}

/* Green dot: this team's instance of the lab is running. */
.lab-tile__live {
  display: inline-block;
  width: 10px;
  height: 10px;
  margin-right: 6px;
  border-radius: 50%;
  background: #10b981;
  box-shadow: 0 0 0 0 rgba(16, 185, 129, 0.55);
  vertical-align: 1px;
  animation: lab-live-pulse 1.6s ease-out infinite;
}

/* A ring that grows out of the dot and fades, like a heartbeat. */
@keyframes lab-live-pulse {
  0% {
    box-shadow: 0 0 0 0 rgba(16, 185, 129, 0.55);
  }

  70% {
    box-shadow: 0 0 0 8px rgba(16, 185, 129, 0);
  }

  100% {
    box-shadow: 0 0 0 0 rgba(16, 185, 129, 0);
  }
}

/* People who ask for less motion get a steady dot with a soft ring. */
@media (prefers-reduced-motion: reduce) {
  .lab-tile__live {
    animation: none;
    box-shadow: 0 0 0 3px rgba(16, 185, 129, 0.2);
  }
}

.lab-tile__tag {
  margin-top: 6px;
  font-size: 12.5px;
  font-weight: 500;
  color: var(--text-muted);
}

/* Points sit on the right so the card is balanced: earned out of the lab's total. */
.lab-tile__score {
  flex: none;
  text-align: right;
  line-height: 1.1;
  font-variant-numeric: tabular-nums;
}

.lab-tile__earned {
  display: block;
  font-size: 22px;
  font-weight: 700;
  color: var(--text-primary);
}

.lab-tile--solved .lab-tile__earned {
  color: #047857;
}

.lab-tile__total {
  display: block;
  margin-top: 4px;
  font-size: 11.5px;
  font-weight: 600;
  color: var(--text-muted);
}

.lab-tile__footer {
  margin-top: auto;
  padding-top: 20px;
  border-top: 1px solid var(--border-subtle);
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.lab-tile__meta {
  gap: 8px;
}

.lab-tile__solves {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 12.5px;
  font-weight: 500;
  color: var(--text-muted);
  white-space: nowrap;
}

.lab-tile__progress {
  display: flex;
  align-items: center;
  gap: 12px;
}

.lab-tile__bar {
  flex: 1;
}

.lab-tile__progress-count {
  flex: none;
  font-size: 12px;
  font-weight: 600;
  color: var(--text-secondary);
  font-variant-numeric: tabular-nums;
}
</style>
