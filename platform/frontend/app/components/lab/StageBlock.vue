<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import type { AnswerPayload, LabFormat, Stage } from '~/graphql/types'
import { sortTasks } from '~/utils/labs'
import AnswerTask from './AnswerTask.vue'
import FixTask from './FixTask.vue'

const props = defineProps<{
  stage: Stage
  format: LabFormat
  index: number
  syncKey?: unknown
  disabled?: boolean
}>()
const emit = defineEmits<{ answered: [payload: AnswerPayload]; 'hint-taken': [] }>()
const { t } = useI18n()

const tasks = computed(() => {
  let question = 0
  let fix = 0
  const fixCount = props.stage.tasks.filter((task) => task.kind === 'FIX').length
  return sortTasks(props.stage.tasks).map((task) => {
    let label: string
    if (task.kind === 'QUESTION') label = t('task.question', { n: ++question })
    else if (task.kind === 'FLAG') label = t('task.flag')
    else label = fixCount > 1 ? t('task.fixN', { n: ++fix }) : t('task.fix')
    return { task, label }
  })
})

// One task is open at a time. On entering the lab it is the first one still to do, in order;
// when that task gets done, the next one opens.
const isOpenable = (task: Stage['tasks'][number]) =>
  !task.done && task.attemptsLeft !== 0 && (task.kind !== 'FIX' || task.canAttempt || task.locked)
const nextTaskId = () => tasks.value.find((item) => isOpenable(item.task))?.task.id ?? null

const openId = ref<string | null>(nextTaskId())
let advance: ReturnType<typeof setTimeout> | null = null
watch(
  () => ({
    id: openId.value,
    done: !!tasks.value.find((item) => item.task.id === openId.value)?.task.done,
  }),
  (now, before) => {
    // Only when the task that is open has just been answered. Opening a task that was
    // already done (to look at its answer) must leave it open.
    if (now.id !== before.id || !now.done || before.done) return
    // Leave the "Correct" message visible for a moment, then move on.
    advance = setTimeout(() => {
      openId.value = nextTaskId()
    }, 1500)
  },
)
onBeforeUnmount(() => {
  if (advance) clearTimeout(advance)
})

function setOpen(id: string, open: boolean) {
  if (advance) clearTimeout(advance)
  openId.value = open ? id : null
}

// A guided lab's goal is in its description, so its block is just titled "Tasks"; a chain
// names each stage.
const title = computed(() =>
  props.format === 'CHAINED'
    ? t('stage.chainedTitle', { n: props.index + 1, title: props.stage.title })
    : t('stage.tasks'),
)
</script>

<template>
  <section class="ctf-card stage" data-test="stage" :data-stage="stage.key">
    <div class="d-flex align-start flex-wrap stage__head">
      <div class="stage__title-block">
        <div class="section-title">{{ title }}</div>
      </div>
      <v-spacer />
      <span v-if="stage.flagCaptured" class="pill pill--done" data-test="stage-captured">
        <v-icon size="14" icon="mdi-flag-checkered" />
        {{ $t('stage.captured') }}
      </span>
    </div>

    <template v-for="item in tasks" :key="item.task.id">
      <FixTask
        v-if="item.task.kind === 'FIX'"
        :task="item.task"
        :label="item.label"
        :disabled="disabled"
        :open="openId === item.task.id"
        @update:open="setOpen(item.task.id, $event)"
        @answered="emit('answered', $event)"
      />
      <AnswerTask
        v-else
        :task="item.task"
        :label="item.label"
        :sync-key="syncKey"
        :disabled="disabled"
        :open="openId === item.task.id"
        @update:open="setOpen(item.task.id, $event)"
        @answered="emit('answered', $event)"
        @hint-taken="emit('hint-taken')"
      />
    </template>
  </section>
</template>

<style scoped>
.stage__head {
  gap: 8px;
  margin-bottom: 12px;
}
</style>
