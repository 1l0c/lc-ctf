<script setup lang="ts">
import EmptyState from '~/components/common/EmptyState.vue'
import SectionHeader from '~/components/common/SectionHeader.vue'
import type { WrongAnswer } from '~/graphql/types'

// Answers are typed by participants: rendered as text only, never as HTML.
defineProps<{ answers: WrongAnswer[]; busy?: string | null }>()
const emit = defineEmits<{ accept: [answer: WrongAnswer] }>()

const key = (a: WrongAnswer) => `accept:${a.taskId}:${a.answer}`
</script>

<template>
  <section data-test="wrong-section">
    <SectionHeader
      icon="mdi-help-circle-outline"
      :title="$t('control.wrong.title')"
      :count="answers.length"
    />
    <EmptyState v-if="!answers.length" icon="mdi-check-all" :title="$t('control.wrong.empty')" />
    <div v-else class="table-card">
      <div class="table-scroll">
        <table class="ctf-table" data-test="wrong-table">
          <thead>
            <tr>
              <th>{{ $t('control.wrong.question') }}</th>
              <th>{{ $t('control.wrong.answer') }}</th>
              <th class="num">{{ $t('control.wrong.count') }}</th>
              <th class="actions">
                <span class="sr-only">{{ $t('control.actions') }}</span>
              </th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="answer in answers"
              :key="key(answer)"
              data-test="wrong-answer"
              :data-task-id="answer.taskId"
            >
              <td class="wrong__question">
                <div class="mono control-slug">{{ answer.labSlug }}</div>
                <div>{{ answer.prompt }}</div>
              </td>
              <td class="wrong__answer">
                <code class="wrong__code" data-test="wrong-answer-text">{{ answer.answer }}</code>
              </td>
              <td class="num strong">{{ answer.count }}</td>
              <td class="actions">
                <v-btn
                  size="small"
                  variant="outlined"
                  color="success"
                  prepend-icon="mdi-check"
                  :loading="busy === key(answer)"
                  data-test="wrong-accept"
                  @click="emit('accept', answer)"
                >
                  {{ $t('control.wrong.accept') }}
                </v-btn>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </section>
</template>

<style scoped>
.wrong__question {
  min-width: 220px;
}

.wrong__answer {
  max-width: 320px;
}

.wrong__code {
  display: inline-block;
  max-width: 100%;
  max-height: 72px;
  overflow: auto;
  padding: 2px 6px;
  border-radius: 4px;
  background: var(--bg-subtle);
  font-size: 12.5px;
  color: var(--text-body);
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
</style>
