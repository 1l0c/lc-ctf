<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

type Unit = 'minutes' | 'hours' | 'days' | 'years' | 'none'

/**
 * A length of time: a whole number and its unit. The model is the length in minutes, 'none' for
 * no time limit (only with `allowNone`), or null while the number is not valid.
 */
const props = defineProps<{
  label: string
  initial: number
  allowNone?: boolean
  /** Prefix of the data-test attributes: `<name>` on the number, `<name>-unit` on the unit. */
  name: string
}>()
const model = defineModel<number | 'none' | null>({ required: true })
const { t } = useI18n()

// The only bound is what the API's 32-bit count of seconds can carry (~68 years).
const MAX_MINUTES = Math.floor((2 ** 31 - 1) / 60)
const UNIT_MINUTES = { minutes: 1, hours: 60, days: 24 * 60, years: 365 * 24 * 60 }

const amount = ref(String(props.initial))
const unit = ref<Unit>('minutes')
const units = computed(() =>
  (['minutes', 'hours', 'days', 'years', ...(props.allowNone ? ['none'] : [])] as Unit[]).map(
    (value) => ({
      value,
      title: t(`control.session.units.${value}`),
    }),
  ),
)

const length = computed(() => {
  if (unit.value === 'none') return 'none'
  const value = Number(amount.value)
  const minutes = value * UNIT_MINUTES[unit.value]
  return Number.isInteger(value) && value >= 1 && minutes <= MAX_MINUTES ? minutes : null
})
watch(length, (value) => (model.value = value), { immediate: true })
const error = computed(() => (length.value === null ? t('control.session.durationInvalid') : ''))
</script>

<template>
  <div class="d-flex align-start" style="gap: 8px">
    <v-text-field
      v-if="unit !== 'none'"
      v-model="amount"
      type="number"
      min="1"
      :label="label"
      :error-messages="error"
      style="width: 130px"
      :data-test="name"
    />
    <v-select
      v-model="unit"
      :items="units"
      :label="unit === 'none' ? label : undefined"
      :aria-label="$t('control.session.unit')"
      variant="outlined"
      density="compact"
      style="width: 130px"
      :data-test="`${name}-unit`"
    />
  </div>
</template>
