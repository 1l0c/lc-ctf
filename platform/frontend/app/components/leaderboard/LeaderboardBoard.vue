<script setup lang="ts">
import { onMounted, ref, shallowRef } from 'vue'
import EmptyState from '~/components/common/EmptyState.vue'
import SectionHeader from '~/components/common/SectionHeader.vue'
import SessionTimer from '~/components/layout/SessionTimer.vue'
import LeaderboardTable from './LeaderboardTable.vue'
import { usePolling } from '~/composables/usePolling'
import { useSession } from '~/composables/useSession'
import type { Leaderboard } from '~/graphql/types'
import { useServices } from '~/services'
import { formatClock } from '~/utils/time'

const props = withDefaults(defineProps<{ pollIntervalMs?: number; projector?: boolean }>(), {
  pollIntervalMs: 5000,
  projector: false,
})
const emit = defineEmits<{ 'toggle-projector': [on: boolean] }>()

const session = useSession()
const board = shallowRef<Leaderboard | null>(null)
const loadFailed = ref(false)

const poller = usePolling(async () => {
  try {
    board.value = await useServices().leaderboard.getLeaderboard()
    loadFailed.value = false
  } catch (err) {
    loadFailed.value = board.value === null
    throw err
  }
}, props.pollIntervalMs)
onMounted(() => poller.start())
</script>

<template>
  <div
    class="page-container leaderboard-page"
    :class="{ 'leaderboard-page--projector': projector }"
    data-test="leaderboard-page"
    :data-projector="projector ? 'on' : 'off'"
  >
    <div class="d-flex align-center flex-wrap mb-6" style="gap: 12px">
      <div v-if="projector" class="leaderboard-page__logo" aria-hidden="true">
        <v-icon size="24" color="white" icon="mdi-shield-lock-outline" />
      </div>
      <div style="min-width: 0">
        <h1 class="page-title">{{ $t('leaderboard.title') }}</h1>
        <p class="page-subtitle mt-1">
          {{
            projector
              ? $t('app.title')
              : board?.frozen
                ? $t('leaderboard.subtitleFrozen')
                : $t('leaderboard.subtitle')
          }}
        </p>
      </div>
      <v-spacer />
      <SessionTimer
        v-if="projector"
        :event="session.event.value"
        :sync-key="session.fetchedAt.value"
      />
      <v-btn
        :variant="projector ? 'text' : 'outlined'"
        color="grey-darken-3"
        :prepend-icon="projector ? 'mdi-fullscreen-exit' : 'mdi-projector-screen-outline'"
        data-test="projector-toggle"
        @click="emit('toggle-projector', !projector)"
      >
        {{ projector ? $t('leaderboard.exitProjector') : $t('leaderboard.projector') }}
      </v-btn>
    </div>

    <v-alert
      v-if="board?.frozen"
      type="info"
      icon="mdi-snowflake"
      class="mb-4"
      data-test="frozen-banner"
    >
      {{
        board.frozenAt
          ? $t('leaderboard.frozenLive', { at: formatClock(board.frozenAt) ?? '' })
          : $t('leaderboard.frozen')
      }}
    </v-alert>

    <div v-if="board === null && !loadFailed">
      <v-skeleton-loader type="table" class="table-card" />
    </div>

    <EmptyState
      v-else-if="loadFailed"
      icon="mdi-cloud-alert-outline"
      :title="$t('leaderboard.loadErrorTitle')"
      :text="$t('leaderboard.loadErrorText')"
      data-test="leaderboard-error"
    >
      <v-btn variant="outlined" color="grey-darken-3" @click="poller.refresh()">
        {{ $t('common.retry') }}
      </v-btn>
    </EmptyState>

    <template v-else-if="board">
      <section>
        <SectionHeader
          icon="mdi-podium"
          :title="$t('leaderboard.ranking')"
          :count="board.rows.length"
        />
        <EmptyState
          v-if="!board.rows.length"
          icon="mdi-account-group-outline"
          :title="$t('leaderboard.emptyTitle')"
          :text="$t('leaderboard.emptyText')"
        />
        <LeaderboardTable v-else :rows="board.rows" :projector="projector" />
        <p v-if="!projector && board.rows.length" class="page-subtitle mt-2">
          {{ $t('leaderboard.tieBreak') }}
        </p>
      </section>
    </template>
  </div>
</template>

<style scoped>
.leaderboard-page__logo {
  width: 44px;
  height: 44px;
  flex-shrink: 0;
  border-radius: 50%;
  background: var(--accent-primary);
  display: flex;
  align-items: center;
  justify-content: center;
}

.leaderboard-page--projector {
  max-width: none;
  padding: 32px 48px;
}

.leaderboard-page--projector .page-title {
  font-size: 36px;
}

.leaderboard-page--projector .page-subtitle {
  font-size: 18px;
}

.leaderboard-page--projector :deep(.section-title) {
  font-size: 22px;
}

.leaderboard-page--projector :deep(.session-timer) {
  height: 40px;
  font-size: 20px;
  padding: 0 16px;
}
</style>
