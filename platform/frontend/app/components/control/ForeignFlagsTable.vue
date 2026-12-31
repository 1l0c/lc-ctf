<script setup lang="ts">
import EmptyState from '~/components/common/EmptyState.vue'
import SectionHeader from '~/components/common/SectionHeader.vue'
import type { ForeignFlag } from '~/graphql/types'
import { formatDateTime } from '~/utils/time'

// A team submitted another team's valid flag: a sign of copying.
defineProps<{ flags: ForeignFlag[] }>()
</script>

<template>
  <section data-test="foreign-section">
    <SectionHeader
      icon="mdi-content-copy"
      :title="$t('control.foreign.title')"
      :count="flags.length"
      :tone="flags.length ? 'danger' : 'slate'"
    />
    <p class="page-subtitle mb-3">{{ $t('control.foreign.help') }}</p>
    <EmptyState
      v-if="!flags.length"
      icon="mdi-shield-check-outline"
      :title="$t('control.foreign.empty')"
    />
    <div v-else class="table-card">
      <div class="table-scroll">
        <table class="ctf-table" data-test="foreign-table">
          <thead>
            <tr>
              <th>{{ $t('control.foreign.when') }}</th>
              <th>{{ $t('control.foreign.lab') }}</th>
              <th>{{ $t('control.foreign.by') }}</th>
              <th>{{ $t('control.foreign.owner') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="(flag, i) in flags"
              :key="`${flag.createdAt}-${flag.submittedByTeamId}-${i}`"
              data-test="foreign-flag"
            >
              <td class="nowrap">{{ formatDateTime(flag.createdAt) ?? '—' }}</td>
              <td class="mono nowrap">{{ flag.labSlug }} / {{ flag.stageKey }}</td>
              <td class="strong control-name" data-test="foreign-by">
                {{ flag.submittedByTeamName }}
              </td>
              <td class="control-name" data-test="foreign-owner">{{ flag.ownerTeamName }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </section>
</template>
