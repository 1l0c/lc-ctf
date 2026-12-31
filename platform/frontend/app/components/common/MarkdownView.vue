<script setup lang="ts">
import { computed } from 'vue'
import { renderMarkdown } from '~/utils/markdown'

const props = defineProps<{ source: string | null | undefined }>()

// markdown-it escapes raw HTML (html: false) and DOMPurify sanitises the result.
const html = computed(() => renderMarkdown(props.source))
</script>

<template>
  <!-- eslint-disable-next-line vue/no-v-html -- sanitised by renderMarkdown -->
  <div class="markdown-body" data-test="markdown" v-html="html" />
</template>
