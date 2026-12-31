<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Task } from '~/graphql/types'
import { useServices } from '~/services'
import ConfirmDialog from '~/components/common/ConfirmDialog.vue'

// One hint per task: a question's own hint, or the stage's hint on the flag task.
const props = defineProps<{
  task: Pick<Task, 'id' | 'hasHint' | 'hintTaken' | 'hint' | 'hintCost'>
  disabled?: boolean
}>()
const emit = defineEmits<{ taken: [hint: string] }>()
const { t } = useI18n()

const confirmOpen = ref(false)
const loading = ref(false)
const errorText = ref<string | null>(null)
const localHint = ref<string | null>(null)

const hint = computed(() => props.task.hint ?? localHint.value)
const taken = computed(() => props.task.hintTaken || localHint.value !== null)

async function take() {
  loading.value = true
  errorText.value = null
  try {
    const payload = await useServices().labs.takeHint(props.task.id)
    if (payload.ok && payload.hint != null) {
      localHint.value = payload.hint
      emit('taken', payload.hint)
    } else {
      errorText.value = payload.message || t('errors.generic')
    }
  } catch {
    errorText.value = t('errors.network')
  } finally {
    loading.value = false
    confirmOpen.value = false
  }
}
</script>

<template>
  <div v-if="task.hasHint" class="hint" data-test="hint">
    <div v-if="taken && hint" class="hint__box prewrap" data-test="hint-text">
      <v-icon size="16" icon="mdi-lightbulb-on-outline" class="hint__icon" />
      <span>{{ hint }}</span>
    </div>
    <template v-else-if="!taken">
      <v-btn
        variant="outlined"
        color="grey-darken-3"
        size="small"
        prepend-icon="mdi-lightbulb-outline"
        :disabled="disabled"
        data-test="hint-button"
        @click="confirmOpen = true"
      >
        {{ $t('hint.button', { cost: task.hintCost }) }}
      </v-btn>
      <ConfirmDialog
        v-model="confirmOpen"
        :title="$t('hint.confirmTitle')"
        :text="$t('hint.confirmText', { cost: task.hintCost })"
        :confirm-label="$t('hint.confirm', { cost: task.hintCost })"
        :loading="loading"
        @confirm="take"
      />
    </template>
    <div v-if="errorText" class="hint__error" data-test="hint-error">{{ errorText }}</div>
  </div>
</template>

<style scoped>
.hint__box {
  display: flex;
  gap: 8px;
  padding: 8px 12px;
  background: #fffbeb;
  border: 1px solid #fde68a;
  border-radius: 8px;
  font-size: 13px;
  color: var(--text-body);
}

.hint__icon {
  color: #b45309;
  margin-top: 1px;
}

.hint__error {
  margin-top: 4px;
  font-size: 12.5px;
  font-weight: 600;
  color: #b91c1c;
}
</style>
