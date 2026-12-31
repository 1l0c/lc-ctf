<script setup lang="ts">
withDefaults(
  defineProps<{
    icon: string
    title: string
    count?: number | null
    tone?: 'slate' | 'danger' | 'accent'
  }>(),
  { count: null, tone: 'slate' },
)
</script>

<template>
  <div class="section-header" data-test="section-header">
    <span
      class="section-header__icon"
      :class="tone !== 'slate' ? `section-header__icon--${tone}` : undefined"
      aria-hidden="true"
    >
      <v-icon size="16" :icon="icon" />
    </span>
    <h2 class="section-title">{{ title }}</h2>
    <span v-if="count != null" class="pill pill--neutral" data-test="section-count">
      {{ count }}
    </span>
    <v-spacer />
    <slot />
  </div>
</template>
