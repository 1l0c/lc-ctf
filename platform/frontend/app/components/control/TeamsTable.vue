<script setup lang="ts">
import EmptyState from '~/components/common/EmptyState.vue'
import SectionHeader from '~/components/common/SectionHeader.vue'
import type { ControlTeam } from '~/graphql/types'
import { formatDateTime } from '~/utils/time'

// Team names are attacker-controlled: text only.
defineProps<{ teams: ControlTeam[]; busy?: string | null }>()
const emit = defineEmits<{ delete: [team: ControlTeam] }>()
</script>

<template>
  <section data-test="teams-section">
    <SectionHeader
      icon="mdi-account-group-outline"
      :title="$t('control.teams.title')"
      :count="teams.length"
    />
    <EmptyState
      v-if="!teams.length"
      icon="mdi-account-group-outline"
      :title="$t('control.teams.empty')"
    />
    <div v-else class="table-card">
      <div class="table-scroll">
        <table class="ctf-table" data-test="teams-table">
          <thead>
            <tr>
              <th>{{ $t('control.teams.name') }}</th>
              <th>{{ $t('control.teams.joinCode') }}</th>
              <th class="num">{{ $t('control.teams.score') }}</th>
              <th class="num">{{ $t('control.teams.flags') }}</th>
              <th>{{ $t('control.teams.created') }}</th>
              <th class="actions">
                <span class="sr-only">{{ $t('control.actions') }}</span>
              </th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="team in teams" :key="team.id" data-test="control-team" :data-id="team.id">
              <td class="strong control-name" data-test="team-name">{{ team.name }}</td>
              <td class="mono nowrap">{{ team.joinCode }}</td>
              <td class="num strong">{{ team.score }}</td>
              <td class="num">{{ team.flags }}</td>
              <td class="nowrap">{{ formatDateTime(team.createdAt) ?? '—' }}</td>
              <td class="actions">
                <v-btn
                  size="small"
                  variant="outlined"
                  color="error"
                  prepend-icon="mdi-delete-outline"
                  :loading="busy === `team:${team.id}`"
                  data-test="team-delete"
                  @click="emit('delete', team)"
                >
                  {{ $t('control.teams.delete') }}
                </v-btn>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </section>
</template>
