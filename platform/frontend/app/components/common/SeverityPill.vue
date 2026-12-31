<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { AdvisorySeverity } from '~/graphql/types'

// Advisory severity pill: critical red, high orange, medium amber, low sky.
const props = defineProps<{ severity: AdvisorySeverity | string }>()
const { t } = useI18n()

const TONES: Record<AdvisorySeverity, string> = {
  CRITICAL: 'red',
  HIGH: 'orange',
  MEDIUM: 'amber',
  LOW: 'sky',
}

const tone = computed(() => TONES[props.severity as AdvisorySeverity] ?? 'neutral')
const label = computed(() => {
  switch (props.severity) {
    case 'CRITICAL':
      return t('severity.critical')
    case 'HIGH':
      return t('severity.high')
    case 'MEDIUM':
      return t('severity.medium')
    case 'LOW':
      return t('severity.low')
    default:
      return props.severity
  }
})
</script>

<template>
  <span class="pill" :class="`pill--${tone}`" data-test="severity-pill" :data-severity="severity">
    {{ label }}
  </span>
</template>
