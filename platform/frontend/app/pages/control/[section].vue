<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import EmptyState from '~/components/common/EmptyState.vue'
import ControlPanel from '~/components/control/ControlPanel.vue'
import { controlPath, DEFAULT_CONTROL_SECTION, findControlSection } from '~/utils/controlSections'

// Staff only: the middleware lets anyone in and the panel shows a sign-in state to non-staff,
// since the API itself refuses (null `control`, `not_staff` errors).
definePageMeta({ staffOnly: true })

const { t } = useI18n()
const route = useRoute()
const config = useRuntimeConfig()

const section = computed(() => findControlSection(String(route.params.section ?? '')))

useHead({ title: () => (section.value ? t(section.value.title) : t('control.title')) })
</script>

<template>
  <!-- One panel instance for every section, so moving between them keeps the loaded data. -->
  <ControlPanel
    v-if="section"
    :section="section.key"
    :poll-interval-ms="Number(config.public.pollIntervalMs) || 5000"
  />
  <div v-else class="page-container">
    <EmptyState
      icon="mdi-tune-variant"
      :title="$t('control.notFoundTitle')"
      :text="$t('control.notFoundText')"
      data-test="control-section-not-found"
    >
      <v-btn variant="outlined" color="grey-darken-3" :to="controlPath(DEFAULT_CONTROL_SECTION)">
        {{ $t('control.session.title') }}
      </v-btn>
    </EmptyState>
  </div>
</template>
