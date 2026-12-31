<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import ToolboxGrid from '~/components/toolbox/ToolboxGrid.vue'

const { t } = useI18n()
useHead({ title: () => t('toolbox.title') })
</script>

<template>
  <div class="page-container">
    <div class="mb-6">
      <h1 class="page-title">{{ $t('toolbox.title') }}</h1>
      <p class="page-subtitle mt-1">{{ $t('toolbox.subtitle') }}</p>
    </div>
    <ToolboxGrid />
  </div>
</template>
