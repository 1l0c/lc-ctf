<script setup lang="ts">
import { onBeforeUnmount, ref } from 'vue'
import { copyText } from '~/utils/clipboard'

const props = defineProps<{ text: string; disabled?: boolean }>()
const copied = ref(false)
let timer: ReturnType<typeof setTimeout> | null = null

async function copy() {
  copied.value = await copyText(props.text)
  if (timer) clearTimeout(timer)
  timer = setTimeout(() => (copied.value = false), 1500)
}

onBeforeUnmount(() => {
  if (timer) clearTimeout(timer)
})
</script>

<template>
  <v-btn
    variant="text"
    size="small"
    :prepend-icon="copied ? 'mdi-check' : 'mdi-content-copy'"
    :disabled="disabled || !text"
    data-test="copy-button"
    @click="copy"
  >
    {{ copied ? $t('common.copied') : $t('common.copy') }}
  </v-btn>
</template>
