<script setup lang="ts">
// The revealed solution, in four parts: the answers to the questions, the exploit
// walkthrough, the fix, and what to take away.
import { computed } from 'vue'
import type { Lab } from '~/graphql/types'
import DiffView from '~/components/common/DiffView.vue'
import MarkdownView from '~/components/common/MarkdownView.vue'
import { splitSolution } from '~/utils/solution'

const props = defineProps<{
  lab: Pick<Lab, 'solution' | 'takeaway' | 'solutionAnswers' | 'solutionFixes' | 'format'>
}>()

// The walkthrough text mixes analysis, exploit and fix; each section gets only its part.
const parts = computed(() => splitSolution(props.lab.solution))
const answers = computed(() => props.lab.solutionAnswers ?? [])
const fixes = computed(() => props.lab.solutionFixes ?? [])
// A chain has several stages: say which one each fix belongs to.
const chained = computed(() => props.lab.format === 'CHAINED')
</script>

<template>
  <section class="ctf-card solution" data-test="lab-solution">
    <div class="d-flex align-center mb-4" style="gap: 8px">
      <v-icon size="20" icon="mdi-book-open-variant" class="text-muted" />
      <span class="section-title">{{ $t('lab.solution') }}</span>
    </div>

    <div v-if="answers.length" class="solution__part" data-test="solution-questions">
      <div class="solution__heading">
        <v-icon size="18" icon="mdi-help-circle-outline" />
        {{ $t('lab.solutionParts.questions') }}
      </div>
      <ol class="solution__answers">
        <li v-for="(item, i) in answers" :key="i" data-test="solution-answer">
          <div class="solution__prompt">{{ item.prompt }}</div>
          <code class="solution__answer">{{ item.answer }}</code>
        </li>
      </ol>
    </div>

    <div v-if="parts.exploit" class="solution__part" data-test="solution-exploit">
      <div class="solution__heading">
        <v-icon size="18" icon="mdi-flag-outline" />
        {{ $t('lab.solutionParts.exploit') }}
      </div>
      <MarkdownView :source="parts.exploit" />
    </div>

    <div v-if="fixes.length || parts.fix" class="solution__part" data-test="solution-fix">
      <div class="solution__heading">
        <v-icon size="18" icon="mdi-source-branch-check" />
        {{ $t('lab.solutionParts.fix') }}
      </div>
      <MarkdownView
        v-if="parts.fix"
        :source="parts.fix"
        class="mb-3"
        data-test="solution-fix-text"
      />
      <div v-for="(fix, i) in fixes" :key="i" class="solution__fix" data-test="solution-fix-item">
        <div class="solution__prompt">
          <template v-if="chained">{{ fix.stageTitle }}: </template>{{ fix.prompt }}
        </div>
        <DiffView :diff="fix.diff" />
        <MarkdownView v-if="fix.why" :source="fix.why" class="mt-2" />
      </div>
    </div>

    <div
      v-if="lab.takeaway"
      class="solution__part solution__part--takeaway"
      data-test="lab-takeaway"
    >
      <div class="solution__heading solution__heading--takeaway">
        <v-icon size="18" icon="mdi-school-outline" />
        {{ $t('lab.solutionParts.takeaway') }}
      </div>
      <MarkdownView :source="lab.takeaway" />
    </div>
  </section>
</template>

<style scoped>
.solution {
  border-color: #bae6fd;
}

.solution__part + .solution__part {
  margin-top: 20px;
  padding-top: 20px;
  border-top: 1px solid var(--border-subtle);
}

.solution__heading {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
  font-size: 12px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: var(--text-secondary);
}

.solution__answers {
  margin: 0;
  padding-left: 20px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.solution__prompt {
  font-size: 13.5px;
  font-weight: 600;
  color: var(--text-primary);
  margin-bottom: 4px;
}

.solution__answer {
  display: inline-block;
  padding: 2px 8px;
  border: 1px solid #a7f3d0;
  border-radius: 6px;
  background: #ecfdf5;
  font-family: var(--font-mono);
  font-size: 13px;
  font-weight: 600;
  color: #047857;
  overflow-wrap: anywhere;
}

.solution__fix + .solution__fix {
  margin-top: 16px;
}

.solution__part--takeaway {
  padding: 16px;
  border: 1px solid #a7f3d0 !important;
  border-radius: 10px;
  background: #ecfdf5;
}

.solution__heading--takeaway {
  color: #047857;
}
</style>
