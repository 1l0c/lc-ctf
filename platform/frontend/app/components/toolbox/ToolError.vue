<script setup lang="ts">
defineProps<{ text: string }>()
</script>

<template>
  <div class="tool-error" role="alert" data-test="tool-error">
    <v-icon size="16" icon="mdi-alert-circle-outline" />
    <span>{{ text }}</span>
  </div>
</template>

<style scoped>
.tool-error {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 8px 12px;
  background: #fee2e2;
  border: 1px solid #fca5a5;
  border-radius: 8px;
  font-size: 13px;
  font-weight: 600;
  color: #b91c1c;
  overflow-wrap: anywhere;
}
</style>
