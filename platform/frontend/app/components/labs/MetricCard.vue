<script setup lang="ts">
defineProps<{ label: string; value: string | number; icon: string; caption?: string }>()
</script>

<template>
  <div class="ctf-card metric-card" data-test="metric-card">
    <div class="d-flex align-center justify-space-between mb-2">
      <span class="metric-label">{{ label }}</span>
      <v-icon size="20" :icon="icon" class="text-muted" />
    </div>
    <div class="metric-value" data-test="metric-value">{{ value }}</div>
    <div v-if="caption" class="metric-card__caption mt-1">{{ caption }}</div>
  </div>
</template>

<style scoped>
.metric-card {
  height: 100%;
}

.metric-card__caption {
  font-size: 12px;
  font-weight: 500;
  color: var(--text-muted);
}

.metric-value {
  font-variant-numeric: tabular-nums;
}
</style>
