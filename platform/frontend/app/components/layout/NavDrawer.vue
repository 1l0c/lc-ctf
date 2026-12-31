<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import type { Team } from '~/graphql/types'
import { visibleSections } from '~/utils/navigation'
import { isNavItemActive } from '~/utils/routeMatch'

const props = defineProps<{ isStaff: boolean; currentPath: string; team: Team | null }>()
const open = defineModel<boolean | null>({ default: null })

const sections = computed(() =>
  visibleSections(props.isStaff).map((section) => ({
    ...section,
    items: section.items.map((item) => ({
      ...item,
      active: isNavItemActive(props.currentPath, item),
      children: item.children?.map((child) => ({
        ...child,
        active: isNavItemActive(props.currentPath, child),
      })),
    })),
  })),
)

// Dropdown groups (Toolbox, Control) are closed until the participant opens them, except the
// one whose page is being shown: it opens by itself, with that page marked. A group closed by
// hand on its own page carries the active mark instead.
const expanded = ref<Record<string, boolean>>({})
const activeGroups = computed(() =>
  sections.value
    .flatMap((section) => section.items)
    .filter((item) => item.children && item.active)
    .map((item) => item.key),
)
watch(
  () => activeGroups.value.join(','),
  () => {
    for (const key of activeGroups.value) expanded.value[key] = true
  },
  { immediate: true },
)

function toggle(key: string) {
  expanded.value[key] = !expanded.value[key]
}

const initials = computed(() => {
  const name = props.team?.name?.trim() ?? ''
  return name
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? '')
    .join('')
})
</script>

<template>
  <v-navigation-drawer v-model="open" width="320" class="nav-drawer" data-test="nav-drawer">
    <nav class="nav-drawer__body" :aria-label="$t('nav.label')">
      <div v-for="section in sections" :key="section.key" class="nav-section">
        <div class="category-header nav-section__title">{{ $t(section.title) }}</div>
        <template v-for="item in section.items" :key="item.key">
          <template v-if="item.children">
            <button
              type="button"
              class="nav-row nav-row--group"
              :class="{
                'nav-row--open': expanded[item.key],
                'nav-row--active': item.active && !expanded[item.key],
              }"
              :aria-expanded="!!expanded[item.key]"
              :aria-controls="`nav-group-${item.key}`"
              :data-test="`nav-${item.key}`"
              @click="toggle(item.key)"
            >
              <v-icon size="18" :icon="item.icon" class="nav-row__icon" />
              <span class="nav-row__label">{{ $t(item.label) }}</span>
              <v-icon size="18" icon="mdi-chevron-down" class="nav-row__chevron" />
            </button>
            <div v-show="expanded[item.key]" :id="`nav-group-${item.key}`" class="nav-group">
              <RouterLink
                v-for="child in item.children"
                :key="child.key"
                :to="child.to"
                class="nav-row nav-row--child"
                :class="{ 'nav-row--active': child.active }"
                :aria-current="child.active ? 'page' : undefined"
                :data-test="`nav-${child.key}`"
              >
                <v-icon size="16" :icon="child.icon" class="nav-row__icon" />
                <span class="nav-row__label">{{ $t(child.label) }}</span>
              </RouterLink>
            </div>
          </template>
          <RouterLink
            v-else
            :to="item.to"
            class="nav-row"
            :class="{ 'nav-row--active': item.active }"
            :aria-current="item.active ? 'page' : undefined"
            :data-test="`nav-${item.key}`"
          >
            <v-icon size="18" :icon="item.icon" class="nav-row__icon" />
            <span class="nav-row__label">{{ $t(item.label) }}</span>
          </RouterLink>
        </template>
      </div>
    </nav>

    <template v-if="team" #append>
      <div class="nav-drawer__footer">
        <div class="team-card" data-test="drawer-team">
          <div class="team-card__avatar" aria-hidden="true">{{ initials }}</div>
          <div class="team-card__text">
            <div class="team-card__name">{{ team.name }}</div>
            <div v-if="team.joinCode" class="team-card__sub">
              {{ $t('nav.joinCode') }}
              <span class="mono">{{ team.joinCode }}</span>
            </div>
          </div>
        </div>
      </div>
    </template>
  </v-navigation-drawer>
</template>

<style scoped>
.nav-drawer {
  border-right: 1.5px solid var(--border-subtle) !important;
  background: #ffffff;
}

.nav-drawer__body {
  padding: 4px 12px 16px;
}

.nav-section__title {
  margin: 20px 0 6px 12px;
}

.nav-row {
  position: relative;
  display: flex;
  align-items: center;
  gap: 12px;
  height: 36px;
  padding: 8px 12px;
  margin-bottom: 2px;
  border-radius: 8px;
  color: var(--text-secondary);
  font-size: 13.5px;
  font-weight: 600;
  line-height: 1.3;
  text-decoration: none;
  transition: background-color 0.15s ease;
}

.nav-row--group {
  width: 100%;
  border: 0;
  background: transparent;
  font-family: inherit;
  text-align: left;
  cursor: pointer;
}

.nav-row__label {
  flex: 1;
  min-width: 0;
}

.nav-row__chevron {
  color: var(--text-muted);
  transition: transform 0.15s ease;
}

.nav-row--open .nav-row__chevron {
  transform: rotate(180deg);
}

.nav-row--child {
  padding-left: 24px;
  font-size: 13px;
}

.nav-row:hover {
  background: var(--bg-canvas);
  color: var(--text-primary);
}

.nav-row:focus-visible {
  outline: 2px solid var(--accent-primary);
  outline-offset: 1px;
}

.nav-row__icon {
  color: var(--text-secondary);
}

.nav-row--active,
.nav-row--active:hover {
  background: var(--accent-surface);
  color: var(--accent-active);
  font-weight: 700;
  border-top-left-radius: 0;
  border-bottom-left-radius: 0;
}

.nav-row--active::before {
  content: '';
  position: absolute;
  left: 0;
  top: 0;
  bottom: 0;
  width: 4px;
  background: var(--accent-primary);
  border-radius: 4px 0 0 4px;
}

.nav-row--active .nav-row__icon {
  color: var(--accent-primary);
}

.nav-drawer__footer {
  border-top: 1.5px solid var(--border-subtle);
  padding: 12px;
}

.team-card {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}

.team-card__avatar {
  width: 36px;
  height: 36px;
  flex-shrink: 0;
  border-radius: 50%;
  background: var(--accent-surface);
  color: var(--accent-active);
  font-size: 13px;
  font-weight: 700;
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
}

.team-card__text {
  min-width: 0;
}

.team-card__name {
  font-size: 13px;
  font-weight: 700;
  color: var(--text-primary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.team-card__sub {
  font-size: 11.5px;
  color: var(--text-muted);
}
</style>
