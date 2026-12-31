<script setup lang="ts">
import { computed } from 'vue'
import { parseUnifiedDiff, type DiffLineType } from '~/utils/diff'

const props = defineProps<{ diff: string }>()

const MARKERS: Record<DiffLineType, string> = { add: '+', del: '-', ctx: ' ', hunk: '', meta: '' }

const lines = computed(() =>
  parseUnifiedDiff(props.diff).map((line) => ({ ...line, marker: MARKERS[line.type] })),
)
</script>

<template>
  <div class="diff-view code-surface" data-test="diff-view">
    <table class="diff-view__table">
      <tbody>
        <tr
          v-for="(line, i) in lines"
          :key="i"
          :class="`diff-line diff-line--${line.type}`"
          :data-type="line.type"
        >
          <td class="diff-line__no" aria-hidden="true">{{ line.oldNo ?? '' }}</td>
          <td class="diff-line__no" aria-hidden="true">{{ line.newNo ?? '' }}</td>
          <td class="diff-line__marker">{{ line.marker }}</td>
          <td class="diff-line__text">{{ line.text }}</td>
        </tr>
      </tbody>
    </table>
  </div>
</template>

<style scoped>
.diff-view {
  max-height: 360px;
}

.diff-view__table {
  border-collapse: collapse;
  width: 100%;
}

.diff-line td {
  padding: 0 8px;
  vertical-align: top;
  white-space: pre;
}

/* Long lines wrap inside their row so the diff stays readable in narrow columns. */
.diff-line__text {
  width: 100%;
  white-space: pre-wrap !important;
  overflow-wrap: anywhere;
}

.diff-line__no {
  width: 1%;
  text-align: right;
  color: var(--text-muted);
  user-select: none;
  background: var(--bg-subtle);
}

.diff-line__marker {
  width: 1%;
  user-select: none;
  font-weight: 600;
}

.diff-line--add {
  background: #dcfce7;
}

.diff-line--add .diff-line__marker,
.diff-line--add .diff-line__text {
  color: #166534;
}

.diff-line--add .diff-line__no {
  background: #bbf7d0;
}

.diff-line--del {
  background: #fee2e2;
}

.diff-line--del .diff-line__marker,
.diff-line--del .diff-line__text {
  color: #991b1b;
}

.diff-line--del .diff-line__no {
  background: #fecaca;
}

.diff-line--hunk {
  background: var(--accent-surface);
  color: var(--accent-active);
}

.diff-line--meta {
  color: var(--text-muted-strong);
  font-weight: 600;
}
</style>
