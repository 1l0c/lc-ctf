<script setup lang="ts">
import { computed } from 'vue'
import { highlightCode } from '~/utils/highlight'

const props = defineProps<{ code: string; language?: string | null }>()

const lineCount = computed(() => {
  const text = props.code.endsWith('\n') ? props.code.slice(0, -1) : props.code
  return text.split('\n').length
})

// Prism escapes the code; the output is sanitised to <span class> only.
const html = computed(() => highlightCode(props.code, props.language))
</script>

<template>
  <div class="code-view code-surface" data-test="code-view">
    <div class="code-view__gutter" aria-hidden="true">
      <span v-for="n in lineCount" :key="n">{{ n }}</span>
    </div>
    <!-- eslint-disable-next-line vue/no-v-html -- sanitised by highlightCode -->
    <pre class="code-view__pre"><code v-html="html" /></pre>
  </div>
</template>

<style scoped>
.code-view {
  display: flex;
  /* The parent can set --code-max-height (the source browser fits it to the window). */
  max-height: var(--code-max-height, 560px);
}

.code-view__gutter {
  position: sticky;
  left: 0;
  display: flex;
  flex-direction: column;
  flex-shrink: 0;
  padding: 12px 8px 12px 12px;
  text-align: right;
  color: var(--text-muted);
  background: var(--bg-subtle);
  border-right: 1px solid var(--border-subtle);
  user-select: none;
  min-height: 100%;
}

.code-view__pre {
  margin: 0;
  padding: 12px 16px;
  flex: 1;
  white-space: pre;
  tab-size: 4;
}

.code-view__pre code {
  font-family: inherit;
  background: none;
  padding: 0;
}
</style>
