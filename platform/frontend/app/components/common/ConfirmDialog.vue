<script setup lang="ts">
withDefaults(
  defineProps<{
    title: string
    text?: string
    confirmLabel: string
    cancelLabel?: string
    confirmColor?: string
    loading?: boolean
    /** Keeps the confirm button disabled, for example until a confirmation word is typed. */
    confirmDisabled?: boolean
  }>(),
  {
    confirmColor: 'accent',
    loading: false,
    confirmDisabled: false,
    text: undefined,
    cancelLabel: undefined,
  },
)

const open = defineModel<boolean>({ default: false })
const emit = defineEmits<{ confirm: [] }>()
</script>

<template>
  <v-dialog v-model="open" max-width="460" :persistent="loading">
    <v-card class="confirm-dialog" data-test="confirm-dialog">
      <div class="confirm-dialog__title">{{ title }}</div>
      <div class="confirm-dialog__text">
        <slot>{{ text }}</slot>
      </div>
      <v-card-actions class="confirm-dialog__actions">
        <v-spacer />
        <v-btn
          variant="outlined"
          color="grey-darken-1"
          :disabled="loading"
          data-test="confirm-cancel"
          @click="open = false"
        >
          {{ cancelLabel ?? $t('common.cancel') }}
        </v-btn>
        <v-btn
          variant="elevated"
          :color="confirmColor"
          :loading="loading"
          :disabled="confirmDisabled"
          data-test="confirm-ok"
          @click="emit('confirm')"
        >
          {{ confirmLabel }}
        </v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>

<style scoped>
.confirm-dialog {
  border: 1px solid var(--border-subtle);
  border-radius: 12px !important;
  padding: 24px 24px 16px;
}

.confirm-dialog__title {
  font-size: 16px;
  font-weight: 700;
  line-height: 1.3;
  color: var(--text-primary);
  margin-bottom: 8px;
}

.confirm-dialog__text {
  font-size: 13.5px;
  line-height: 1.5;
  color: var(--text-secondary);
}

.confirm-dialog__actions {
  padding: 16px 0 0;
  min-height: 0;
  gap: 8px;
}
</style>
