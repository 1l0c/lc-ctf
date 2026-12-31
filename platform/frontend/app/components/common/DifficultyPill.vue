<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { difficultyTone, isDifficulty } from '~/utils/difficulty'

const props = defineProps<{ difficulty: string }>()
const { t } = useI18n()

const tone = computed(() => difficultyTone(props.difficulty))
const label = computed(() =>
  isDifficulty(props.difficulty) ? t(`difficulty.${props.difficulty}`) : props.difficulty,
)
</script>

<template>
  <span class="pill" :class="`pill--${tone}`" data-test="difficulty-pill">{{ label }}</span>
</template>
