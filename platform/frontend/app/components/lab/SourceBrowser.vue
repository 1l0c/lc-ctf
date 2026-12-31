<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { SourceFile } from '~/graphql/types'
import CodeView from '~/components/common/CodeView.vue'
import EmptyState from '~/components/common/EmptyState.vue'
import { fileTreeRows, parentFolders } from '~/utils/fileTree'

const props = defineProps<{ files: SourceFile[] }>()

const selected = ref(props.files[0]?.path ?? null)
// Folders the participant closed; everything is open to begin with.
const collapsed = ref(new Set<string>())

watch(
  () => props.files.map((f) => f.path).join('\n'),
  () => {
    if (!props.files.some((f) => f.path === selected.value)) {
      selected.value = props.files[0]?.path ?? null
    }
  },
)

const current = computed(() => props.files.find((f) => f.path === selected.value) ?? null)
const rows = computed(() =>
  fileTreeRows(
    props.files.map((f) => f.path),
    collapsed.value,
  ),
)

// The code box ends at the bottom of the window instead of running off it: its height is
// the space left under its own top edge (measured with the page scrolled to the top).
const MIN_CODE_HEIGHT = 320
const BOTTOM_GAP = 24
const APP_BAR = 56
const codeBox = ref<HTMLElement | null>(null)
const codeHeight = ref<number | null>(null)

function fitCode() {
  const box = codeBox.value
  if (!box || typeof window === 'undefined') return
  const top = box.getBoundingClientRect().top + window.scrollY
  const below = window.innerHeight - top - BOTTOM_GAP
  // Too little room under it (it starts near or below the fold): then it gets the window
  // height under the app bar, which fits once the reader scrolls it into view.
  const fallback = window.innerHeight - APP_BAR - 2 * BOTTOM_GAP
  codeHeight.value = Math.max(MIN_CODE_HEIGHT, below >= MIN_CODE_HEIGHT ? below : fallback)
}

let observer: ResizeObserver | null = null
onMounted(() => {
  void nextTick(fitCode)
  window.addEventListener('resize', fitCode)
  // The space above the code changes when the page above it does (description, alerts, tree).
  if (typeof ResizeObserver !== 'undefined') {
    observer = new ResizeObserver(fitCode)
    observer.observe(document.body)
  }
})
onBeforeUnmount(() => {
  window.removeEventListener('resize', fitCode)
  observer?.disconnect()
})
watch([selected, collapsed], () => void nextTick(fitCode))

function toggleFolder(path: string) {
  const next = new Set(collapsed.value)
  if (next.has(path)) next.delete(path)
  else next.add(path)
  collapsed.value = next
}

function select(path: string) {
  selected.value = path
}

// A closed folder that holds the open file is marked, so the file is not lost from view.
const holdsSelected = (folder: string) =>
  !!selected.value && parentFolders(selected.value).includes(folder)
</script>

<template>
  <section class="ctf-card source-browser" data-test="source-browser">
    <div class="section-title mb-3">{{ $t('lab.source.title') }}</div>
    <EmptyState
      v-if="!files.length"
      icon="mdi-file-code-outline"
      :title="$t('lab.source.emptyTitle')"
      :text="$t('lab.source.emptyText')"
    />
    <div v-else class="source-browser__body">
      <nav class="source-tree" :aria-label="$t('lab.source.files')" data-test="source-tree">
        <template v-for="row in rows" :key="`${row.kind}:${row.path}`">
          <button
            v-if="row.kind === 'folder'"
            type="button"
            class="source-tree__row source-tree__row--folder"
            :class="{
              'source-tree__row--holds': collapsed.has(row.path) && holdsSelected(row.path),
            }"
            :style="{ paddingLeft: `${8 + row.depth * 16}px` }"
            :aria-expanded="!collapsed.has(row.path)"
            :title="row.path"
            data-test="source-folder"
            @click="toggleFolder(row.path)"
          >
            <v-icon
              size="16"
              :icon="collapsed.has(row.path) ? 'mdi-chevron-right' : 'mdi-chevron-down'"
              class="source-tree__chevron"
            />
            <v-icon
              size="16"
              :icon="collapsed.has(row.path) ? 'mdi-folder-outline' : 'mdi-folder-open-outline'"
              class="source-tree__icon"
            />
            <span class="source-tree__name">{{ row.name }}</span>
          </button>
          <button
            v-else
            type="button"
            class="source-tree__row source-tree__row--file"
            :class="{ 'source-tree__row--active': row.path === selected }"
            :style="{ paddingLeft: `${8 + row.depth * 16 + 20}px` }"
            :aria-current="row.path === selected ? 'true' : undefined"
            :title="row.path"
            data-test="source-file"
            @click="select(row.path)"
          >
            <v-icon size="16" icon="mdi-file-code-outline" class="source-tree__icon" />
            <span class="source-tree__name">{{ row.name }}</span>
          </button>
        </template>
      </nav>
      <div
        v-if="current"
        ref="codeBox"
        class="source-browser__code"
        :style="codeHeight ? { '--code-max-height': `${codeHeight}px` } : undefined"
        :data-file="current.path"
        data-test="source-code"
      >
        <CodeView :code="current.content" :language="current.language" />
      </div>
    </div>
  </section>
</template>

<style scoped>
.source-browser {
  container-type: inline-size;
}

.source-browser__body {
  display: grid;
  grid-template-columns: minmax(160px, 220px) minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}

.source-tree {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 8px;
  border: 1px solid var(--border-subtle);
  border-radius: 8px;
  background: var(--bg-canvas);
  max-height: 480px;
  overflow: auto;
}

.source-tree__row {
  display: flex;
  align-items: center;
  gap: 6px;
  min-height: 28px;
  padding: 4px 8px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  font-family: var(--font-mono);
  font-size: 12.5px;
  color: var(--text-secondary);
  text-align: left;
  cursor: pointer;
}

.source-tree__row:hover {
  background: #eef2f7;
  color: var(--text-primary);
}

.source-tree__row:focus-visible {
  outline: 2px solid var(--accent-primary);
  outline-offset: 1px;
}

.source-tree__row--folder {
  font-weight: 600;
  color: var(--text-primary);
}

.source-tree__row--active,
.source-tree__row--active:hover {
  background: var(--accent-surface);
  color: var(--accent-active);
  font-weight: 600;
}

.source-tree__row--holds .source-tree__name {
  color: var(--accent-active);
}

.source-tree__chevron,
.source-tree__icon {
  flex: none;
  color: var(--text-muted);
}

.source-tree__row--active .source-tree__icon {
  color: var(--accent-primary);
}

.source-tree__name {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.source-browser__code {
  min-width: 0;
}

/* Unless the card is wide enough for both, the tree goes above the code so the code keeps
   the full width (a laptop with the menu open, phones). */
@container (max-width: 820px) {
  .source-browser__body {
    grid-template-columns: minmax(0, 1fr);
  }

  /* Tall enough for a typical lab's whole tree, so nothing is hidden behind a scroll. */
  .source-tree {
    max-height: 320px;
  }
}
</style>
