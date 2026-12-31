<script setup lang="ts">
import type { Event, Team } from '~/graphql/types'
import SessionTimer from './SessionTimer.vue'

defineProps<{
  event: Event | null
  team: Team | null
  isStaff: boolean
  syncKey?: unknown
  showMenu?: boolean
}>()

const emit = defineEmits<{ 'toggle-drawer': [] }>()
</script>

<template>
  <v-app-bar flat height="56" class="app-bar" data-test="app-bar">
    <div class="d-flex align-center app-bar__left">
      <v-btn
        v-if="showMenu"
        icon
        variant="text"
        size="36"
        class="ghost-btn"
        :aria-label="$t('appBar.toggleMenu')"
        data-test="toggle-drawer"
        @click="emit('toggle-drawer')"
      >
        <v-icon size="20" icon="mdi-menu" />
      </v-btn>
      <div class="app-bar__logo" aria-hidden="true">
        <v-icon size="18" color="white" icon="mdi-shield-lock-outline" />
      </div>
      <span class="app-bar__title">{{ $t('app.title') }}</span>
    </div>

    <v-spacer />

    <div class="d-flex align-center app-bar__right">
      <SessionTimer :event="event" :sync-key="syncKey" />
      <template v-if="team">
        <div class="toolbar-divider d-none d-sm-block" />
        <div class="app-bar__team" data-test="team-info">
          <v-icon size="18" icon="mdi-account-group-outline" class="text-muted" />
          <span class="app-bar__team-name" data-test="team-name">{{ team.name }}</span>
          <span class="pill pill--accent" data-test="team-score">
            {{ $t('appBar.points', { points: team.score }) }}
          </span>
        </div>
      </template>
      <span v-else-if="isStaff" class="pill pill--neutral" data-test="staff-pill">
        {{ $t('appBar.facilitator') }}
      </span>
    </div>
  </v-app-bar>
</template>

<style scoped>
.app-bar {
  background: #ffffff !important;
  border-bottom: 1px solid var(--border-subtle) !important;
}

.app-bar :deep(.v-toolbar__content) {
  padding: 0 16px;
}

.app-bar__left {
  gap: 12px;
  min-width: 0;
}

.app-bar__right {
  gap: 12px;
  min-width: 0;
}

.app-bar__logo {
  width: 32px;
  height: 32px;
  flex-shrink: 0;
  border-radius: 50%;
  background: var(--accent-primary);
  display: flex;
  align-items: center;
  justify-content: center;
}

.app-bar__title {
  font-size: 15px;
  font-weight: 700;
  line-height: 1.2;
  color: var(--text-primary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.app-bar__team {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.app-bar__team-name {
  font-size: 13px;
  font-weight: 700;
  color: var(--text-primary);
  max-width: 200px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.toolbar-divider {
  width: 1px;
  height: 24px;
  background: var(--border-strong);
  margin: 0 4px;
}

.v-btn.ghost-btn {
  border-radius: 6px !important;
  color: var(--text-muted);
}

@media (max-width: 600px) {
  .app-bar__title {
    display: none;
  }

  .app-bar__team-name {
    max-width: 96px;
  }
}
</style>
