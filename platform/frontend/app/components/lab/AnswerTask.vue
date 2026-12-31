<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import type { AnswerPayload, Task } from '~/graphql/types'
import { useCountdown } from '~/composables/useCountdown'
import { useServices } from '~/services'
import { formatDuration } from '~/utils/time'
import HintButton from './HintButton.vue'

/** A QUESTION or FLAG task: one text answer, with the format hint and the rate-limit cooldown. */
const props = defineProps<{
  task: Task
  /** Shown before the prompt, for example "Question 2". */
  label: string
  syncKey?: unknown
  disabled?: boolean
}>()
const emit = defineEmits<{ answered: [payload: AnswerPayload]; 'hint-taken': [] }>()
const { t } = useI18n()

// Collapsed until opened. The stage keeps one task open at a time through v-model:open;
// on its own the task just remembers its state.
const open = defineModel<boolean>('open', { default: false })
const answer = ref('')
const submitting = ref(false)
const feedback = ref<{ type: 'success' | 'error'; text: string } | null>(null)

const cooldown = useCountdown(() => props.task.cooldownSeconds || null, {
  syncKey: () => props.syncKey,
})
const cooldownLeft = computed(() => cooldown.remaining.value ?? 0)

const isFlag = computed(() => props.task.kind === 'FLAG')
// lab.toml has no text for the implicit flag task: fall back to translated defaults.
const prompt = computed(() => props.task.prompt || (isFlag.value ? t('task.flagPrompt') : ''))
// The server sends the shape of the expected answer (letters and digits as *), so the
// placeholder shows how long the answer is.
const placeholder = computed(
  () =>
    props.task.answerMask ||
    (isFlag.value ? t('task.flagPlaceholder') : t('task.answerPlaceholder')),
)
// A question accepts three wrong answers, then it is closed for the team.
const attemptsLeft = computed(() => props.task.attemptsLeft ?? null)
const closed = computed(() => !props.task.done && attemptsLeft.value === 0)

const canSubmit = computed(
  () =>
    !props.disabled &&
    !closed.value &&
    !submitting.value &&
    cooldownLeft.value === 0 &&
    answer.value.trim().length > 0,
)

async function submit() {
  if (!canSubmit.value) return
  submitting.value = true
  feedback.value = null
  try {
    const payload = await useServices().labs.submitAnswer(props.task.id, answer.value.trim())
    if (payload.cooldownSeconds) cooldown.reset(payload.cooldownSeconds)
    if (payload.ok && payload.correct) {
      feedback.value = {
        type: 'success',
        text: t('task.correct', { points: payload.pointsAwarded ?? props.task.points }),
      }
      answer.value = ''
    } else if (payload.ok) {
      feedback.value = { type: 'error', text: payload.message || t('task.incorrect') }
    } else {
      feedback.value = { type: 'error', text: payload.message || t('errors.generic') }
    }
    emit('answered', payload)
  } catch {
    feedback.value = { type: 'error', text: t('errors.network') }
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <div
    class="task"
    :class="{ 'task--done': task.done }"
    data-test="answer-task"
    :data-kind="task.kind"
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
          task.done ? 'mdi-check-circle' : isFlag ? 'mdi-flag-outline' : 'mdi-help-circle-outline'
        "
        :class="task.done ? 'text-success' : 'text-muted'"
      />
      <span class="task__label">{{ label }}</span>
      <v-spacer />
      <span class="pill pill--neutral" data-test="task-points">
        {{ $t('task.points', { points: task.points }) }}
      </span>
      <span v-if="task.done" class="pill pill--done" data-test="task-done">
        {{ isFlag ? $t('task.captured') : $t('task.done') }}
      </span>
      <span v-else-if="closed" class="pill pill--neutral" data-test="task-closed-badge">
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
      <p v-if="prompt" class="task__prompt prewrap">{{ prompt }}</p>

      <HintButton
        v-if="task.hasHint && (!task.done || task.hintTaken)"
        :task="task"
        :disabled="disabled"
        class="mb-3"
        @taken="emit('hint-taken')"
      />

      <!-- Done: the box stays, disabled, showing what the team answered. -->
      <div v-if="task.done" class="d-flex align-start task__row" data-test="answer-done">
        <v-text-field
          :model-value="task.myAnswer ?? ''"
          :placeholder="$t('task.answered')"
          :aria-label="label"
          :class="{ mono: isFlag }"
          disabled
          hide-details
          data-test="answer-given"
        />
        <v-btn variant="elevated" color="success" height="40" disabled>
          {{ $t('task.submit') }}
        </v-btn>
      </div>

      <div v-else-if="closed" class="task__closed" data-test="task-closed">
        <v-icon size="16" icon="mdi-lock-outline" />
        {{ $t('task.noAttemptsLeft') }}
      </div>

      <form v-else class="task__form" data-test="answer-form" @submit.prevent="submit">
        <div class="d-flex align-start task__row">
          <v-text-field
            v-model="answer"
            :placeholder="placeholder"
            :aria-label="label"
            :disabled="disabled || submitting"
            :class="{ mono: isFlag }"
            hide-details
            autocomplete="off"
            spellcheck="false"
            maxlength="500"
            data-test="answer-input"
          />
          <v-btn
            type="submit"
            variant="elevated"
            color="success"
            height="40"
            :loading="submitting"
            :disabled="!canSubmit"
            data-test="answer-submit"
          >
            {{ $t('task.submit') }}
          </v-btn>
        </div>
        <div
          v-if="attemptsLeft !== null"
          class="task__hint"
          :class="{ 'task__attempts--last': attemptsLeft === 1 }"
          data-test="attempts-left"
        >
          {{ $t('task.attemptsLeft', { count: attemptsLeft }, attemptsLeft) }}
        </div>
        <div v-if="cooldownLeft > 0" class="task__cooldown" data-test="cooldown">
          <v-icon size="14" icon="mdi-timer-sand" />
          {{ $t('task.cooldown', { time: formatDuration(cooldownLeft) }) }}
        </div>
      </form>

      <div
        v-if="feedback"
        class="task__feedback"
        :class="`task__feedback--${feedback.type}`"
        role="status"
        data-test="answer-feedback"
      >
        {{ feedback.text }}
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

.task__closed {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  border-radius: 8px;
  background: var(--bg-subtle, #f1f5f9);
  font-size: 13px;
  font-weight: 600;
  color: var(--text-secondary);
}

.task__attempts--last {
  color: #b45309;
  font-weight: 600;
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

.task__row {
  gap: 8px;
}

.task__hint,
.task__cooldown {
  display: flex;
  align-items: center;
  gap: 4px;
  margin-top: 4px;
  font-size: 12px;
  color: var(--text-muted);
}

.task__cooldown {
  color: #b45309;
  font-weight: 600;
}

.task__feedback {
  margin-top: 8px;
  font-size: 13px;
  font-weight: 600;
  overflow-wrap: anywhere;
}

.task__feedback--success {
  color: #047857;
}

.task__feedback--error {
  color: #b91c1c;
}
</style>
