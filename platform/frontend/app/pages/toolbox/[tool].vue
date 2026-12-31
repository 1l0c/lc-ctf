<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import EmptyState from '~/components/common/EmptyState.vue'
import { findTool } from '~/utils/toolbox/registry'

const { t } = useI18n()
const route = useRoute()

const tool = computed(() => findTool(String(route.params.tool ?? '')))

useHead({
  title: () => (tool.value ? t(`toolbox.${tool.value.messages}.title`) : t('toolbox.title')),
})
</script>

<template>
  <div class="page-container tool-page">
    <template v-if="tool">
      <div class="d-flex align-center mb-6" style="gap: 12px">
        <span class="section-header__icon section-header__icon--accent" aria-hidden="true">
          <v-icon size="16" :icon="tool.icon" />
        </span>
        <div>
          <h1 class="page-title">{{ $t(`toolbox.${tool.messages}.title`) }}</h1>
          <p class="page-subtitle mt-1">{{ $t(`toolbox.${tool.messages}.description`) }}</p>
        </div>
      </div>
      <!-- Keyed so switching between tools mounts a fresh component with empty fields. -->
      <section :key="tool.key" class="ctf-card" data-test="tool-card" :data-tool="tool.key">
        <component :is="tool.component" />
      </section>
      <p class="page-subtitle mt-3">
        {{ tool.labData ? $t('toolbox.labDataSubtitle') : $t('toolbox.subtitle') }}
      </p>
    </template>

    <EmptyState
      v-else
      icon="mdi-toolbox-outline"
      :title="$t('toolbox.notFoundTitle')"
      :text="$t('toolbox.notFoundText')"
      data-test="tool-not-found"
    >
      <v-btn variant="outlined" color="grey-darken-3" to="/toolbox">
        {{ $t('toolbox.allTools') }}
      </v-btn>
    </EmptyState>
  </div>
</template>

<style scoped>
.tool-page {
  max-width: 880px;
}
</style>
