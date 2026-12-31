<script setup lang="ts">
import type { LeaderboardRow } from '~/graphql/types'
import { formatClock } from '~/utils/time'

// Team names are chosen by participants: they are rendered as text only ({{ }}).
defineProps<{ rows: LeaderboardRow[]; projector?: boolean }>()

const medal = (rank: number) => (rank <= 3 ? `leaderboard__rank--${rank}` : undefined)
</script>

<template>
  <div class="table-card" :class="{ 'leaderboard--projector': projector }">
    <div class="table-scroll">
      <table class="ctf-table leaderboard" data-test="leaderboard-table">
        <thead>
          <tr>
            <th class="leaderboard__rank-col">{{ $t('leaderboard.columns.rank') }}</th>
            <th>{{ $t('leaderboard.columns.team') }}</th>
            <th class="num">{{ $t('leaderboard.columns.score') }}</th>
            <th class="num">{{ $t('leaderboard.columns.flags') }}</th>
            <th class="num">{{ $t('leaderboard.columns.fixes') }}</th>
            <th class="num">{{ $t('leaderboard.columns.hints') }}</th>
            <th class="num">{{ $t('leaderboard.columns.lastFlag') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="row in rows"
            :key="row.teamId"
            :class="{ 'is-viewer': row.isViewer }"
            :aria-current="row.isViewer ? 'true' : undefined"
            data-test="leaderboard-row"
            :data-team-id="row.teamId"
          >
            <td class="leaderboard__rank-col">
              <span class="leaderboard__rank" :class="medal(row.rank)" data-test="row-rank">
                {{ row.rank }}
              </span>
            </td>
            <td class="leaderboard__team-cell">
              <div class="leaderboard__team">
                <span class="leaderboard__name" :title="row.teamName" data-test="row-team">
                  {{ row.teamName }}
                </span>
                <span v-if="row.isViewer" class="pill pill--accent" data-test="row-you">
                  {{ $t('leaderboard.you') }}
                </span>
              </div>
            </td>
            <td class="num strong" data-test="row-score">{{ row.score }}</td>
            <td class="num" data-test="row-flags">{{ row.flags }}</td>
            <td class="num" data-test="row-fixes">{{ row.fixes }}</td>
            <td class="num" data-test="row-hints">{{ row.hints }}</td>
            <td class="num" data-test="row-last-flag">{{ formatClock(row.lastFlagAt) ?? '—' }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>

<style scoped>
.leaderboard__rank-col {
  width: 72px;
}

.leaderboard__rank {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 28px;
  height: 28px;
  padding: 0 8px;
  border-radius: 9999px;
  border: 1px solid var(--border-subtle);
  background: var(--bg-subtle);
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  color: var(--text-secondary);
}

.leaderboard__rank--1 {
  background: var(--sev-amber);
  border-color: var(--sev-amber-border);
  color: #ffffff;
}

.leaderboard__rank--2 {
  background: var(--text-muted);
  border-color: var(--text-muted-strong);
  color: #ffffff;
}

.leaderboard__rank--3 {
  background: var(--sev-orange);
  border-color: var(--sev-orange-border);
  color: #ffffff;
}

.leaderboard__team-cell {
  width: 50%;
}

.leaderboard__team {
  display: flex;
  align-items: center;
  gap: 8px;
  /* On narrow screens the table scrolls inside its card instead of crushing the names. */
  min-width: 160px;
}

.leaderboard__team .pill {
  flex-shrink: 0;
}

.leaderboard__name {
  font-weight: 700;
  color: var(--text-primary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  min-width: 0;
  /* Names are at most 40 characters; cap them so one name cannot take over the table. */
  max-width: min(50vw, 640px);
}

/* Projector: larger type for a room display. */
.leaderboard--projector .ctf-table {
  font-size: 22px;
}

.leaderboard--projector .ctf-table th {
  font-size: 16px;
  padding: 16px 24px;
}

.leaderboard--projector .ctf-table td {
  padding: 16px 24px;
}

.leaderboard--projector .leaderboard__rank {
  min-width: 44px;
  height: 44px;
  font-size: 20px;
}

.leaderboard--projector .pill {
  height: 28px;
  font-size: 15px;
  padding: 0 12px;
}
</style>
