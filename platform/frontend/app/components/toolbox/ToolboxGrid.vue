<script setup lang="ts">
import { RouterLink } from 'vue-router'
import { TOOLS, toolPath } from '~/utils/toolbox/registry'
</script>

<template>
  <v-row>
    <v-col v-for="tool in TOOLS" :key="tool.key" cols="12" sm="6" lg="4">
      <RouterLink
        :to="toolPath(tool.key)"
        class="ctf-card tool-link"
        data-test="tool-link"
        :data-tool="tool.key"
      >
        <div class="d-flex align-center mb-1" style="gap: 12px">
          <span class="section-header__icon section-header__icon--accent" aria-hidden="true">
            <v-icon size="16" :icon="tool.icon" />
          </span>
          <h2 class="section-title">{{ $t(`toolbox.${tool.messages}.title`) }}</h2>
        </div>
        <p class="page-subtitle">{{ $t(`toolbox.${tool.messages}.description`) }}</p>
      </RouterLink>
    </v-col>
  </v-row>
</template>

<style scoped>
.tool-link {
  display: block;
  height: 100%;
  text-decoration: none;
  color: inherit;
  transition: border-color 0.15s ease;
}

.tool-link:hover {
  border-color: var(--accent-primary);
}

.tool-link:focus-visible {
  outline: 2px solid var(--accent-primary);
  outline-offset: 1px;
}
</style>
