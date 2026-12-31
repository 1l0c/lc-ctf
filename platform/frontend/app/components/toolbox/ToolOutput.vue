<script setup lang="ts">
import CopyButton from '~/components/common/CopyButton.vue'

// Read-only result box with a label and a copy button. Text only.
defineProps<{ label: string; value: string; note?: string | null }>()
</script>

<template>
  <div class="tool-output" data-test="tool-output">
    <div class="d-flex align-center mb-1">
      <span class="metric-label">{{ label }}</span>
      <v-spacer />
      <CopyButton :text="value" />
    </div>
    <pre class="tool-output__value code-surface" data-test="tool-output-value">{{ value }}</pre>
    <div v-if="note" class="tool-output__note" data-test="tool-output-note">{{ note }}</div>
  </div>
</template>

<style scoped>
.tool-output__value {
  margin: 0;
  padding: 8px 12px;
  min-height: 38px;
  max-height: 240px;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.tool-output__note {
  margin-top: 4px;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--text-muted-strong);
}
</style>
