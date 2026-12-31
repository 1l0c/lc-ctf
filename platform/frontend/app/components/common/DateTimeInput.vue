<script setup lang="ts">
// One date and time picker: a read-only field that opens a single menu with Vuetify's date
// picker and, next to it, hour and minute columns.
// The model is local wall-clock time as "YYYY-MM-DDTHH:MM" (see utils/time.ts).
import { computed, nextTick, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { formatDateTime, parseLocalInputValue, toLocalInputValue } from '~/utils/time'

defineOptions({ inheritAttrs: false })

const props = withDefaults(
  defineProps<{
    label?: string
    /** Earliest selectable day (the time is validated by the caller). */
    min?: Date
    minuteStep?: number
    errorMessages?: string | string[]
  }>(),
  { label: undefined, min: undefined, minuteStep: 5, errorMessages: undefined },
)
const model = defineModel<string>({ default: '' })
const { t } = useI18n()

type ColumnKey = 'hour' | 'minute'

const open = ref(false)
const lists: Partial<Record<ColumnKey, HTMLElement>> = {}
const pad = (n: number) => String(n).padStart(2, '0')

const current = computed(() => parseLocalInputValue(model.value))
const display = computed(() =>
  current.value ? (formatDateTime(current.value.toISOString()) ?? '') : '',
)
const pickerDate = computed(() =>
  current.value
    ? new Date(current.value.getFullYear(), current.value.getMonth(), current.value.getDate())
    : null,
)
const minDay = computed(() => (props.min ? toLocalInputValue(props.min).slice(0, 10) : undefined))

const columns = computed(() => [
  {
    key: 'hour' as const,
    title: t('common.hour'),
    options: Array.from({ length: 24 }, (_, hour) => hour),
    selected: current.value ? current.value.getHours() : null,
  },
  {
    key: 'minute' as const,
    title: t('common.minute'),
    options: Array.from(
      { length: Math.ceil(60 / props.minuteStep) },
      (_, index) => index * props.minuteStep,
    ),
    selected: current.value ? current.value.getMinutes() : null,
  },
])

/** Writes the model from the current value with some parts replaced. */
function update(parts: { day?: Date; hour?: number; minute?: number }) {
  const base = current.value ?? new Date()
  const day = parts.day ?? base
  model.value = toLocalInputValue(
    new Date(
      day.getFullYear(),
      day.getMonth(),
      day.getDate(),
      parts.hour ?? base.getHours(),
      parts.minute ?? base.getMinutes(),
    ),
  )
}

function onDateSelected(value: unknown) {
  if (value instanceof Date) update({ day: value })
}

function select(key: ColumnKey, option: number) {
  update(key === 'hour' ? { hour: option } : { minute: option })
}

function selectNow() {
  const step = props.minuteStep * 60_000
  model.value = toLocalInputValue(new Date(Math.ceil(Date.now() / step) * step))
}

function setList(key: ColumnKey, element: unknown) {
  if (element instanceof HTMLElement) lists[key] = element
}

/** Scrolls each column so its selected row sits in the middle. */
function centerSelection() {
  for (const key of ['hour', 'minute'] as const) {
    const list = lists[key]
    const row = list?.querySelector<HTMLElement>('[aria-selected="true"]')
    if (!list || !row) continue
    list.scrollTo({ top: row.offsetTop - (list.clientHeight - row.offsetHeight) / 2 })
  }
}
watch(model, () => open.value && nextTick(centerSelection))
</script>

<template>
  <v-menu
    v-model="open"
    :close-on-content-click="false"
    min-width="auto"
    @after-enter="centerSelection"
  >
    <template #activator="{ props: menuProps }">
      <v-text-field
        :model-value="display"
        :label="label"
        :error-messages="errorMessages"
        prepend-inner-icon="mdi-calendar-clock-outline"
        readonly
        v-bind="{ ...menuProps, ...$attrs }"
      />
    </template>
    <div class="date-time-panel" data-test="date-time-menu">
      <div class="d-flex flex-wrap">
        <v-date-picker
          :model-value="pickerDate"
          :min="minDay"
          color="accent"
          elevation="0"
          show-adjacent-months
          hide-header
          @update:model-value="onDateSelected"
        />
        <div class="d-flex date-time-panel__time">
          <div v-for="column in columns" :key="column.key" class="date-time-panel__column">
            <div class="date-time-panel__column-title">{{ column.title }}</div>
            <ul
              :ref="(element) => setList(column.key, element)"
              class="date-time-panel__list"
              role="listbox"
              :aria-label="column.title"
              :data-time-column="column.key"
            >
              <li
                v-for="option in column.options"
                :key="option"
                class="date-time-panel__option"
                :class="{ 'date-time-panel__option--selected': option === column.selected }"
                role="option"
                :aria-selected="option === column.selected ? 'true' : 'false'"
                :data-time-option="option"
                @click="select(column.key, option)"
              >
                {{ pad(option) }}
              </li>
            </ul>
          </div>
        </div>
      </div>
      <div class="date-time-panel__footer d-flex align-center justify-space-between">
        <v-btn variant="text" size="small" data-test="date-time-now" @click="selectNow">
          {{ $t('common.now') }}
        </v-btn>
        <v-btn
          variant="elevated"
          color="accent"
          size="small"
          data-test="date-time-ok"
          @click="open = false"
        >
          {{ $t('common.ok') }}
        </v-btn>
      </div>
    </div>
  </v-menu>
</template>

<style scoped>
.date-time-panel {
  padding: 6px;
  border: 1px solid var(--border-subtle);
  border-radius: 8px;
  background: #ffffff;
  box-shadow:
    0 10px 25px -5px rgba(0, 0, 0, 0.08),
    0 8px 10px -6px rgba(0, 0, 0, 0.04);
}

.date-time-panel__time {
  gap: 4px;
  padding: 8px 6px 0 10px;
  border-left: 1px solid var(--border-subtle);
}

.date-time-panel__column {
  width: 64px;
}

.date-time-panel__column-title {
  padding: 4px 0 6px;
  color: var(--text-muted);
  font-size: 12px;
  font-weight: 600;
  text-align: center;
}

.date-time-panel__list {
  --row: 32px;

  height: calc(var(--row) * 8);
  margin: 0;
  padding: calc(var(--row) * 2) 0;
  overflow-y: auto;
  list-style: none;
  border-radius: 6px;
  scrollbar-width: none;
}

.date-time-panel__list::-webkit-scrollbar {
  display: none;
}

.date-time-panel__option {
  display: flex;
  align-items: center;
  justify-content: center;
  height: var(--row);
  margin: 0 4px;
  border-radius: 6px;
  color: var(--text-secondary);
  font-size: 14px;
  font-variant-numeric: tabular-nums;
  cursor: pointer;
  user-select: none;
}

.date-time-panel__option:hover {
  background: #f1f5f9;
}

.date-time-panel__option--selected,
.date-time-panel__option--selected:hover {
  background: var(--accent-primary);
  color: #ffffff;
  font-weight: 600;
}

.date-time-panel__footer {
  margin-top: 6px;
  padding-top: 6px;
  border-top: 1px solid var(--border-subtle);
}
</style>
