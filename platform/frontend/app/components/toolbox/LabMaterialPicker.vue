<script setup lang="ts">
import { computed } from 'vue'
import type { LabMaterialSummary } from '~/services/labs.service'

// Lab selector shared by the commit and advisory viewers. Lab titles are rendered as text.
const props = defineProps<{ labs: LabMaterialSummary[]; label: string }>()
const model = defineModel<string | null>({ required: true })

const options = computed(() =>
  props.labs.map((lab) => ({
    value: lab.slug,
    title: lab.title,
  })),
)
</script>

<template>
  <v-select
    v-model="model"
    :items="options"
    :label="label"
    item-title="title"
    item-value="value"
    variant="outlined"
    density="compact"
    hide-details
    data-test="lab-picker"
  />
</template>
