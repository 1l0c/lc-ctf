import { computed, onMounted, ref, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useServices } from '~/services'
import type { LabMaterialSummary } from '~/services/labs.service'

export type LoadState = 'loading' | 'ready' | 'error'

/**
 * Lab picker of the commit and advisory viewers: lists the visible labs that have material
 * (`count(lab) > 0`), preselects `?lab=<slug>` when it is one of them, keeps the query in sync
 * with the selection and loads the selected lab's items.
 */
export function useLabMaterial<T>(
  count: (lab: LabMaterialSummary) => number,
  fetchItems: (slug: string) => Promise<T[] | null>,
) {
  const route = useRoute()
  const router = useRouter()

  const labs = shallowRef<LabMaterialSummary[]>([])
  const indexState = ref<LoadState>('loading')
  const selected = ref<string | null>(null)
  const items = shallowRef<T[]>([])
  const itemsState = ref<LoadState>('loading')
  /** The slug from `?lab=` when it is not a visible lab with material. */
  const unknownRequested = ref<string | null>(null)
  let request = 0

  const selectedLab = computed(() => labs.value.find((lab) => lab.slug === selected.value) ?? null)

  function requestedSlug(): string | null {
    const value = route.query.lab
    const slug = Array.isArray(value) ? value[0] : value
    return typeof slug === 'string' && slug ? slug : null
  }

  async function loadIndex(): Promise<void> {
    indexState.value = 'loading'
    try {
      const all = await useServices().labs.getLabMaterialIndex()
      labs.value = all.filter((lab) => count(lab) > 0)
      const wanted = requestedSlug()
      const match = labs.value.find((lab) => lab.slug === wanted)
      unknownRequested.value = wanted && !match ? wanted : null
      indexState.value = 'ready'
      selected.value = match?.slug ?? labs.value[0]?.slug ?? null
    } catch {
      indexState.value = 'error'
    }
  }

  async function loadItems(slug: string | null): Promise<void> {
    const id = ++request
    items.value = []
    if (!slug) return
    itemsState.value = 'loading'
    try {
      const result = await fetchItems(slug)
      if (id !== request) return
      items.value = result ?? []
      itemsState.value = 'ready'
    } catch {
      if (id === request) itemsState.value = 'error'
    }
  }

  watch(selected, (slug) => {
    void loadItems(slug)
    if (slug && slug !== requestedSlug()) {
      void router.replace({ query: { ...route.query, lab: slug } }).catch(() => undefined)
    }
  })

  // A link to another lab while the viewer is open (same page, new query).
  watch(
    () => route.query.lab,
    () => {
      const wanted = requestedSlug()
      if (wanted && wanted !== selected.value && labs.value.some((lab) => lab.slug === wanted)) {
        selected.value = wanted
      }
    },
  )

  onMounted(loadIndex)

  return {
    labs,
    indexState,
    selected,
    selectedLab,
    items,
    itemsState,
    unknownRequested,
    reloadIndex: loadIndex,
    reloadItems: () => loadItems(selected.value),
  }
}
