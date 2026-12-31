<script setup lang="ts">
import type { LabFormat } from '~/graphql/types'

defineProps<{ format: LabFormat }>()
</script>

<template>
  <span class="pill pill--neutral" data-test="format-pill">
    <v-icon size="14" :icon="format === 'CHAINED' ? 'mdi-link-variant' : 'mdi-map-marker-path'" />
    {{ format === 'CHAINED' ? $t('format.chained') : $t('format.guided') }}
  </span>
</template>
