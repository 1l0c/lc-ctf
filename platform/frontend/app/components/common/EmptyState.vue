<script setup lang="ts">
defineProps<{ icon: string; title: string; text?: string }>()
</script>

<template>
  <div class="empty-state" data-test="empty-state">
    <v-avatar size="44" color="grey-lighten-4" class="mb-2">
      <v-icon color="grey-darken-2" size="24" :icon="icon" />
    </v-avatar>
    <div class="empty-state__title mb-1">{{ title }}</div>
    <div v-if="text" class="empty-state__text mb-3">{{ text }}</div>
    <slot />
  </div>
</template>

<style scoped>
.empty-state__title {
  font-size: 14px;
  font-weight: 700;
  color: var(--text-secondary);
}

.empty-state__text {
  font-size: 13px;
  color: var(--text-muted);
  max-width: 420px;
}
</style>
