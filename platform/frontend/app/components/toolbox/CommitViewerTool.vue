<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import DiffView from '~/components/common/DiffView.vue'
import EmptyState from '~/components/common/EmptyState.vue'
import { useLabMaterial } from '~/composables/useLabMaterial'
import type { Commit } from '~/graphql/types'
import { useServices } from '~/services'
import { formatDateTime } from '~/utils/time'
import LabMaterialPicker from './LabMaterialPicker.vue'

// Repository history a lab ships in lab.toml ([[commits]], newest first). Everything from the
// lab is rendered as text; diffs go through DiffView.
const { t } = useI18n()
const { labs, indexState, selected, items, itemsState, unknownRequested, reloadIndex } =
  useLabMaterial<Commit>(
    (lab) => lab.commitCount,
    (slug) => useServices().labs.getLabCommits(slug),
  )

function subject(message: string): string {
  return message.split('\n', 1)[0] ?? ''
}

function body(message: string): string {
  const cut = message.indexOf('\n')
  return cut < 0 ? '' : message.slice(cut + 1).trim()
}

function when(iso: string): string {
  return formatDateTime(iso) ?? iso
}
</script>

<template>
  <div data-test="commit-viewer">
    <v-skeleton-loader v-if="indexState === 'loading'" type="list-item-two-line" />

    <EmptyState
      v-else-if="indexState === 'error'"
      icon="mdi-cloud-alert-outline"
      :title="t('toolbox.labMaterial.loadError')"
    >
      <v-btn variant="outlined" color="grey-darken-3" @click="reloadIndex()">
        {{ t('common.retry') }}
      </v-btn>
    </EmptyState>

    <EmptyState
      v-else-if="labs.length === 0"
      icon="mdi-source-commit"
      :title="t('toolbox.commitViewer.noLabsTitle')"
      :text="t('toolbox.commitViewer.noLabsText')"
      data-test="no-labs"
    />

    <template v-else>
      <LabMaterialPicker v-model="selected" :labs="labs" :label="t('toolbox.labMaterial.lab')" />
      <p v-if="unknownRequested" class="tool-help mt-1" data-test="unknown-lab">
        {{ t('toolbox.commitViewer.unknownLab', { slug: unknownRequested }) }}
      </p>

      <div class="mt-4">
        <v-skeleton-loader v-if="itemsState === 'loading'" type="article" />
        <EmptyState
          v-else-if="itemsState === 'error'"
          icon="mdi-cloud-alert-outline"
          :title="t('toolbox.labMaterial.loadError')"
        />
        <EmptyState
          v-else-if="items.length === 0"
          icon="mdi-source-commit"
          :title="t('toolbox.commitViewer.empty')"
        />
        <ol v-else class="commit-list" data-test="commit-list">
          <li
            v-for="commit in items"
            :key="commit.hash"
            class="commit"
            data-test="commit"
            :data-hash="commit.hash"
          >
            <div class="d-flex align-start flex-wrap commit__head">
              <span class="pill pill--accent mono" :title="commit.hash" data-test="commit-hash">
                {{ commit.hash.slice(0, 7) }}
              </span>
              <span class="commit__subject" data-test="commit-subject">
                {{ subject(commit.message) }}
              </span>
            </div>
            <pre v-if="body(commit.message)" class="commit__body" data-test="commit-body">{{
              body(commit.message)
            }}</pre>
            <div class="commit__meta">
              <span data-test="commit-author">{{ commit.author }}</span>
              <span aria-hidden="true">·</span>
              <time :datetime="commit.date" data-test="commit-date">{{ when(commit.date) }}</time>
            </div>
            <DiffView :diff="commit.diff" class="mt-2" />
          </li>
        </ol>
      </div>
    </template>
  </div>
</template>

<style scoped>
.commit-list {
  list-style: none;
  padding: 0;
  margin: 0;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.commit {
  padding-bottom: 16px;
  border-bottom: 1px solid var(--border-subtle);
}

.commit:last-child {
  border-bottom: none;
  padding-bottom: 0;
}

.commit__head {
  gap: 8px;
}

.commit__subject {
  font-size: 14px;
  font-weight: 700;
  color: var(--text-primary);
  overflow-wrap: anywhere;
}

.commit__body {
  margin: 4px 0 0;
  font-family: inherit;
  font-size: 13px;
  color: var(--text-secondary);
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.commit__meta {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-top: 4px;
  font-size: 12.5px;
  font-weight: 500;
  color: var(--text-muted);
  overflow-wrap: anywhere;
}
</style>
