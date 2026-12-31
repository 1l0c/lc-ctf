<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import type { AnswerPayload, Task } from '~/graphql/types'
import { useServices } from '~/services'
import ConfirmDialog from '~/components/common/ConfirmDialog.vue'
import DiffView from '~/components/common/DiffView.vue'
import MarkdownView from '~/components/common/MarkdownView.vue'

/** A FIX task: four diffs, one attempt with a confirm step, then the explanation. */
const props = defineProps<{ task: Task; label: string; disabled?: boolean }>()
const emit = defineEmits<{ answered: [payload: AnswerPayload] }>()
const { t } = useI18n()

// Collapsed until opened. The stage keeps one task open at a time through v-model:open;
// on its own the task just remembers its state.
const open = defineModel<boolean>('open', { default: false })
const selected = ref<string | null>(null)
const confirmOpen = ref(false)
const submitting = ref(false)
const errorText = ref<string | null>(null)

const options = computed(() => props.task.options ?? [])
const answered = computed(() => !props.task.locked && (props.task.done || !props.task.canAttempt))
const chosen = computed(() => options.value.find((o) => o.chosen) ?? null)
const wasCorrect = computed(() => props.task.done || chosen.value?.correct === true)
const letter = (i: number) => String.fromCharCode(65 + i)

function askConfirm() {
  if (!selected.value || props.disabled) return
  errorText.value = null
  confirmOpen.value = true
}

async function submit() {
  if (!selected.value || submitting.value) return
  submitting.value = true
  try {
    const payload = await useServices().labs.submitFix(props.task.id, selected.value)
    if (!payload.ok) errorText.value = payload.message || t('errors.generic')
    emit('answered', payload)
  } catch {
    errorText.value = t('errors.network')
  } finally {
    submitting.value = false
    confirmOpen.value = false
  }
}
</script>

<template>
  <div
    class="task fix-task"
    data-test="fix-task"
    :data-state="task.locked ? 'locked' : answered ? 'answered' : 'open'"
  >
    <button
      type="button"
      class="d-flex align-center task__head task__toggle"
      :aria-expanded="open"
      data-test="task-toggle"
      @click="open = !open"
    >
      <v-icon
        size="18"
        :icon="
          task.locked
            ? 'mdi-lock-outline'
            : task.done
              ? 'mdi-check-circle'
              : 'mdi-source-branch-check'
        "
        :class="task.done ? 'text-success' : 'text-muted'"
      />
      <span class="task__label">{{ label }}</span>
      <v-spacer />
      <span class="pill pill--neutral" data-test="task-points">
        {{ $t('task.points', { points: task.points }) }}
      </span>
      <span v-if="task.done" class="pill pill--done">{{ $t('task.done') }}</span>
      <span v-else-if="answered" class="pill pill--neutral" data-test="task-closed-badge">
        <v-icon size="12" icon="mdi-lock-outline" />
        {{ $t('task.closed') }}
      </span>
      <v-icon
        size="18"
        icon="mdi-chevron-down"
        class="task__chevron"
        :class="{ 'task__chevron--open': open }"
      />
    </button>

    <div v-show="open" class="task__body" data-test="task-body">
      <p class="task__prompt prewrap">{{ task.prompt }}</p>

      <div v-if="task.locked" class="fix-task__locked" data-test="fix-locked">
        <v-icon size="16" icon="mdi-lock-outline" />
        {{ $t('fix.locked') }}
      </div>

      <template v-else-if="!answered">
        <v-alert type="warning" class="mb-3" data-test="fix-warning">
          {{ $t('fix.oneAttempt') }}
        </v-alert>
        <v-radio-group v-model="selected" hide-details :disabled="disabled || submitting">
          <div
            v-for="(option, i) in options"
            :key="option.id"
            class="fix-option"
            :class="{ 'fix-option--selected': selected === option.id }"
            data-test="fix-option"
          >
            <v-radio
              :value="option.id"
              color="accent"
              :label="$t('fix.option', { letter: letter(i) })"
              class="fix-option__radio"
            />
            <DiffView :diff="option.diff" />
          </div>
        </v-radio-group>
        <div class="d-flex align-center mt-3 fix-task__actions">
          <v-btn
            variant="elevated"
            color="success"
            :disabled="disabled || !selected"
            data-test="fix-submit"
            @click="askConfirm"
          >
            {{ $t('fix.submit') }}
          </v-btn>
          <span v-if="!selected" class="fix-task__help">{{ $t('fix.pick') }}</span>
        </div>
        <ConfirmDialog
          v-model="confirmOpen"
          :title="$t('fix.confirmTitle')"
          :text="
            $t('fix.confirmText', {
              letter: letter(options.findIndex((o) => o.id === selected)),
            })
          "
          :confirm-label="$t('fix.confirm')"
          confirm-color="success"
          :loading="submitting"
          @confirm="submit"
        />
      </template>

      <template v-else>
        <v-alert
          :type="wasCorrect ? 'success' : 'error'"
          class="mb-3"
          data-test="fix-result"
          :data-correct="wasCorrect"
        >
          {{ wasCorrect ? $t('fix.correct') : $t('fix.incorrect') }}
        </v-alert>
        <!-- lab.toml texts are hard-wrapped Markdown; render them like the description. -->
        <div v-if="task.explanation" class="fix-task__explanation" data-test="fix-explanation">
          <MarkdownView :source="task.explanation" />
        </div>
        <div
          v-for="(option, i) in options"
          :key="option.id"
          class="fix-option"
          :class="{
            'fix-option--correct': option.correct,
            'fix-option--chosen-wrong': option.chosen && option.correct === false,
          }"
          data-test="fix-option-result"
        >
          <div class="d-flex align-center flex-wrap fix-option__head">
            <span class="fix-option__name">{{ $t('fix.option', { letter: letter(i) }) }}</span>
            <span v-if="option.correct" class="pill pill--done" data-test="fix-correct-badge">
              <v-icon size="14" icon="mdi-check" />
              {{ $t('fix.correctOption') }}
            </span>
            <span v-if="option.chosen" class="pill pill--accent" data-test="fix-chosen-badge">
              {{ $t('fix.yourChoice') }}
            </span>
          </div>
          <DiffView :diff="option.diff" />
          <div v-if="option.why" class="fix-option__why" data-test="fix-why">
            <MarkdownView :source="option.why" />
          </div>
        </div>
      </template>

      <div v-if="errorText" class="task__feedback task__feedback--error" data-test="fix-error">
        {{ errorText }}
      </div>
    </div>
  </div>
</template>

<style scoped>
.task {
  padding: 12px 0;
  border-top: 1px solid var(--border-subtle);
}

.task__head {
  gap: 8px;
}

.task__toggle {
  width: 100%;
  padding: 0;
  border: 0;
  background: transparent;
  font-family: inherit;
  text-align: left;
  cursor: pointer;
}

.task__toggle:focus-visible {
  outline: 2px solid var(--accent-primary);
  outline-offset: 2px;
  border-radius: 6px;
}

.task__chevron {
  color: var(--text-muted);
  transition: transform 0.15s ease;
}

.task__chevron--open {
  transform: rotate(180deg);
}

.task__body {
  padding-top: 8px;
}

.task__label {
  font-size: 12px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: var(--text-muted-strong);
}

.task__prompt {
  margin: 8px 0;
  font-size: 14px;
  font-weight: 500;
  color: var(--text-primary);
}

.fix-task__locked {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  background: var(--bg-subtle);
  border-radius: 8px;
  font-size: 13px;
  color: var(--text-secondary);
}

.fix-option {
  padding: 8px;
  margin-bottom: 8px;
  border: 1px solid var(--border-subtle);
  border-radius: 8px;
  background: #ffffff;
}

.fix-option--selected {
  border-color: var(--accent-primary);
  box-shadow: 0 0 0 3px rgba(0, 129, 186, 0.15);
}

.fix-option--correct {
  border-color: var(--status-done-border);
}

.fix-option--chosen-wrong {
  border-color: #fca5a5;
}

.fix-option__radio :deep(.v-label) {
  font-size: 13px;
  font-weight: 700;
  color: var(--text-primary);
  opacity: 1;
}

.fix-option__head {
  gap: 8px;
  margin-bottom: 8px;
}

.fix-option__name {
  font-size: 13px;
  font-weight: 700;
  color: var(--text-primary);
}

.fix-option__why {
  margin: 8px 0 0;
  font-size: 13px;
  color: var(--text-secondary);
}

.fix-task__explanation :deep(.markdown-body),
.fix-option__why :deep(.markdown-body) {
  font-size: inherit;
  color: inherit;
}

.fix-task__explanation :deep(.markdown-body > :last-child),
.fix-option__why :deep(.markdown-body > :last-child) {
  margin-bottom: 0;
}

.fix-task__actions {
  gap: 12px;
}

.fix-task__help {
  font-size: 12px;
  color: var(--text-muted);
}

.fix-task__explanation {
  font-size: 13.5px;
  color: var(--text-body);
  margin-bottom: 12px;
}

.task__feedback {
  margin-top: 8px;
  font-size: 13px;
  font-weight: 600;
}

.task__feedback--error {
  color: #b91c1c;
}
</style>
