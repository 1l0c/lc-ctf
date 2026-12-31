<script setup lang="ts">
// The teams that solved the whole lab, in the order they did: every task of a guided lab,
// every flag of a chained lab. Collapsed until opened.
import { ref } from 'vue'
import type { Solver } from '~/graphql/types'
import { formatClock } from '~/utils/time'

/** `frozen`: the leaderboard is frozen, so other teams' new solves are not listed yet. */
defineProps<{ solvers: Solver[]; frozen?: boolean }>()
const open = ref(false)
</script>

<template>
  <section class="ctf-card solvers" data-test="lab-solvers">
    <button
      type="button"
      class="d-flex align-center solvers__toggle"
      :aria-expanded="open"
      data-test="lab-solvers-toggle"
      @click="open = !open"
    >
      <v-icon size="18" icon="mdi-account-multiple-check-outline" class="text-muted" />
      <span class="metric-label">{{ $t('stage.solvers') }} ({{ solvers.length }})</span>
      <v-spacer />
      <v-icon
        size="18"
        icon="mdi-chevron-down"
        class="solvers__chevron"
        :class="{ 'solvers__chevron--open': open }"
      />
    </button>
    <div v-show="open" class="mt-2" data-test="lab-solvers-body">
      <ol v-if="solvers.length" class="solver-list">
        <li
          v-for="(solver, i) in solvers"
          :key="solver.teamId"
          class="solver"
          :class="{ 'solver--viewer': solver.isViewer }"
          data-test="lab-solver"
        >
          <span class="solver__rank">{{ i + 1 }}</span>
          <span class="solver__name">{{ solver.teamName }}</span>
          <span v-if="solver.isViewer" class="pill pill--accent">{{ $t('stage.you') }}</span>
          <v-spacer />
          <span class="solver__time">{{ formatClock(solver.solvedAt) }}</span>
        </li>
      </ol>
      <p v-else class="solvers__empty" data-test="lab-no-solvers">{{ $t('stage.noSolvers') }}</p>
      <p v-if="frozen" class="solvers__empty mt-2" data-test="lab-solvers-frozen">
        <v-icon size="14" icon="mdi-snowflake" />
        {{ $t('stage.solversFrozen') }}
      </p>
    </div>
  </section>
</template>

<style scoped>
.solvers__toggle {
  width: 100%;
  gap: 8px;
  padding: 0;
  border: 0;
  background: transparent;
  font-family: inherit;
  text-align: left;
  cursor: pointer;
}

.solvers__toggle:focus-visible {
  outline: 2px solid var(--accent-primary);
  outline-offset: 2px;
  border-radius: 6px;
}

.solvers__chevron {
  color: var(--text-muted);
  transition: transform 0.15s ease;
}

.solvers__chevron--open {
  transform: rotate(180deg);
}

.solvers__empty {
  font-size: 12.5px;
  font-weight: 500;
  color: var(--text-muted);
}

.solver-list {
  list-style: none;
  margin: 0;
  padding: 0;
}

.solver {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 8px;
  border-radius: 8px;
  font-size: 13px;
  color: var(--text-secondary);
}

.solver--viewer {
  background: var(--accent-surface);
}

.solver__rank {
  width: 24px;
  flex: none;
  font-weight: 700;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}

.solver__name {
  min-width: 0;
  font-weight: 600;
  color: var(--text-primary);
  overflow-wrap: anywhere;
}

.solver__time {
  flex: none;
  font-size: 12px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}
</style>
