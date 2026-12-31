<script setup lang="ts">
// Shown when a team that already runs as many instances as the session allows starts another
// lab: one instance goes, the new one comes. With several running, the team picks which one
// (the most recently started is preselected).
import { computed, ref } from 'vue'
import type { RunningLab } from '~/graphql/types'

const props = defineProps<{
  /** Instances the team runs now (the session's limit), most recently started first. */
  running: RunningLab[]
  /** Lab whose instance is started. */
  startTitle: string
  loading?: boolean
}>()
const open = defineModel<boolean>({ default: false })
const emit = defineEmits<{ confirm: [labSlug: string] }>()

const picked = ref<string | null>(null)
// Keeps the choice valid when the list changes; defaults to the most recent instance.
const selected = computed(() =>
  props.running.some((lab) => lab.labSlug === picked.value)
    ? picked.value
    : (props.running[0]?.labSlug ?? null),
)
const choice = computed(() => props.running.length > 1)
</script>

<template>
  <v-dialog v-model="open" max-width="400" :persistent="loading">
    <v-card class="limit-dialog" data-test="instance-limit-dialog">
      <div class="limit-dialog__head">
        <span class="limit-dialog__badge" aria-hidden="true">
          <v-icon size="20" icon="mdi-server-network" />
        </span>
        <div>
          <div class="limit-dialog__title">{{ $t('instance.limit.title') }}</div>
          <div class="limit-dialog__sub">
            {{ $t('instance.limit.sub', { count: running.length }) }}
          </div>
        </div>
      </div>

      <div class="limit-dialog__swap">
        <div
          class="limit-dialog__options"
          :role="choice ? 'radiogroup' : undefined"
          :aria-label="choice ? $t('instance.limit.choose') : undefined"
        >
          <component
            :is="choice ? 'button' : 'div'"
            v-for="lab in running"
            :key="lab.labSlug"
            class="limit-row limit-row--stop"
            :class="{
              'limit-row--option': choice,
              'limit-row--picked': choice && lab.labSlug === selected,
            }"
            :type="choice ? 'button' : undefined"
            :role="choice ? 'radio' : undefined"
            :aria-checked="choice ? lab.labSlug === selected : undefined"
            :disabled="choice ? loading : undefined"
            :data-test="choice ? 'limit-option' : 'limit-stop'"
            @click="choice && (picked = lab.labSlug)"
          >
            <v-icon size="22" icon="mdi-server" class="limit-row__icon" />
            <span class="limit-row__name">{{ lab.labTitle }}</span>
            <span v-if="lab.labSlug === selected" class="pill pill--neutral">
              {{ $t('instance.limit.stop') }}
            </span>
          </component>
        </div>
        <v-icon size="18" icon="mdi-arrow-down" class="limit-dialog__arrow" aria-hidden="true" />
        <div class="limit-row limit-row--start" data-test="limit-start">
          <v-icon size="22" icon="mdi-server" class="limit-row__icon" />
          <span class="limit-row__name">{{ startTitle }}</span>
          <span class="pill pill--done">{{ $t('instance.limit.start') }}</span>
        </div>
      </div>

      <div class="limit-dialog__actions">
        <v-btn
          variant="outlined"
          color="grey-darken-1"
          :disabled="loading"
          data-test="confirm-cancel"
          @click="open = false"
        >
          {{ $t('common.cancel') }}
        </v-btn>
        <v-btn
          variant="elevated"
          color="accent"
          prepend-icon="mdi-play"
          :loading="loading"
          :disabled="!selected"
          data-test="confirm-ok"
          @click="selected && emit('confirm', selected)"
        >
          {{ $t('instance.limit.confirm') }}
        </v-btn>
      </div>
    </v-card>
  </v-dialog>
</template>

<style scoped>
.limit-dialog {
  border: 1px solid var(--border-subtle);
  border-radius: 12px !important;
  padding: 24px;
}

.limit-dialog__head {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 20px;
}

.limit-dialog__badge {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 40px;
  height: 40px;
  flex: none;
  border-radius: 10px;
  background: var(--accent-surface);
  color: var(--accent-primary);
}

.limit-dialog__title {
  font-size: 16px;
  font-weight: 700;
  line-height: 1.3;
  color: var(--text-primary);
}

.limit-dialog__sub {
  margin-top: 2px;
  font-size: 12.5px;
  font-weight: 500;
  color: var(--text-muted);
}

.limit-dialog__swap {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 6px;
}

.limit-dialog__arrow {
  align-self: center;
  color: var(--text-muted);
}

.limit-row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 14px;
  border: 1px solid var(--border-subtle);
  border-radius: 10px;
  background: var(--bg-canvas);
}

.limit-row__icon {
  flex: none;
}

.limit-row__name {
  flex: 1;
  min-width: 0;
  font-size: 14px;
  font-weight: 700;
  color: var(--text-primary);
  overflow-wrap: anywhere;
}

.limit-dialog__options {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.limit-row--option {
  width: 100%;
  font: inherit;
  text-align: left;
  cursor: pointer;
}

.limit-row--option:disabled {
  cursor: default;
}

.limit-row--option:hover:not(:disabled),
.limit-row--picked {
  border-color: var(--accent-primary);
}

.limit-row--picked {
  background: var(--accent-surface);
}

.limit-row--option:focus-visible {
  outline: 2px solid var(--accent-primary);
  outline-offset: 2px;
}

.limit-row--stop .limit-row__icon {
  color: var(--text-muted);
}

.limit-row--stop .limit-row__name {
  color: var(--text-secondary);
}

.limit-row--picked .limit-row__icon {
  color: var(--accent-primary);
}

.limit-row--picked .limit-row__name {
  color: var(--text-primary);
}

.limit-row--start {
  border-color: #a7f3d0;
  background: #ecfdf5;
}

.limit-row--start .limit-row__icon {
  color: #059669;
}

.limit-dialog__actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 24px;
}
</style>
