<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import EmptyState from '~/components/common/EmptyState.vue'
import MarkdownView from '~/components/common/MarkdownView.vue'
import SeverityPill from '~/components/common/SeverityPill.vue'
import { useLabMaterial } from '~/composables/useLabMaterial'
import type { Advisory } from '~/graphql/types'
import { useServices } from '~/services'
import LabMaterialPicker from './LabMaterialPicker.vue'

// Security advisories a lab ships in lab.toml ([[advisories]]). Fields are rendered as text; the
// Markdown body goes through MarkdownView (markdown-it without HTML, then DOMPurify).
const { t } = useI18n()
const { labs, indexState, selected, items, itemsState, unknownRequested, reloadIndex } =
  useLabMaterial<Advisory>(
    (lab) => lab.advisoryCount,
    (slug) => useServices().labs.getLabAdvisories(slug),
  )
</script>

<template>
  <div data-test="advisory-viewer">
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
      icon="mdi-shield-alert-outline"
      :title="t('toolbox.advisoryViewer.noLabsTitle')"
      :text="t('toolbox.advisoryViewer.noLabsText')"
      data-test="no-labs"
    />

    <template v-else>
      <LabMaterialPicker v-model="selected" :labs="labs" :label="t('toolbox.labMaterial.lab')" />
      <p v-if="unknownRequested" class="tool-help mt-1" data-test="unknown-lab">
        {{ t('toolbox.advisoryViewer.unknownLab', { slug: unknownRequested }) }}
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
          icon="mdi-shield-check-outline"
          :title="t('toolbox.advisoryViewer.empty')"
        />
        <div v-else class="advisory-list" data-test="advisory-list">
          <article
            v-for="advisory in items"
            :key="advisory.id"
            class="advisory"
            data-test="advisory"
            :data-id="advisory.id"
          >
            <div class="d-flex align-center flex-wrap advisory__head">
              <SeverityPill :severity="advisory.severity" />
              <span class="advisory__id mono" data-test="advisory-id">{{ advisory.id }}</span>
            </div>
            <h3 class="advisory__title" data-test="advisory-title">{{ advisory.title }}</h3>
            <dl class="advisory__facts">
              <div>
                <dt class="metric-label">{{ t('toolbox.advisoryViewer.package') }}</dt>
                <dd class="mono" data-test="advisory-package">{{ advisory.package }}</dd>
              </div>
              <div>
                <dt class="metric-label">{{ t('toolbox.advisoryViewer.affected') }}</dt>
                <dd class="mono" data-test="advisory-affected">{{ advisory.affected }}</dd>
              </div>
              <div>
                <dt class="metric-label">{{ t('toolbox.advisoryViewer.fixed') }}</dt>
                <dd class="mono" data-test="advisory-fixed">{{ advisory.fixed }}</dd>
              </div>
              <div>
                <dt class="metric-label">{{ t('toolbox.advisoryViewer.published') }}</dt>
                <dd data-test="advisory-published">{{ advisory.published }}</dd>
              </div>
            </dl>
            <MarkdownView :source="advisory.body" />
          </article>
        </div>
      </div>
    </template>
  </div>
</template>

<style scoped>
.advisory-list {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.advisory {
  padding: 16px;
  border: 1px solid var(--border-subtle);
  border-radius: 12px;
  background: var(--bg-surface);
}

.advisory__head {
  gap: 8px;
}

.advisory__id {
  font-size: 13px;
  font-weight: 600;
  color: var(--text-muted-strong);
}

.advisory__title {
  margin: 8px 0;
  font-size: 16px;
  font-weight: 700;
  color: var(--text-primary);
  overflow-wrap: anywhere;
}

.advisory__facts {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
  gap: 8px 16px;
  margin: 0 0 12px;
  padding: 8px 12px;
  background: var(--bg-subtle);
  border-radius: 8px;
}

.advisory__facts dd {
  margin: 2px 0 0;
  font-size: 13px;
  font-weight: 600;
  color: var(--text-secondary);
  overflow-wrap: anywhere;
}
</style>
