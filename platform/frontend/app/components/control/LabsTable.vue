<script setup lang="ts">
import FormatPill from '~/components/common/FormatPill.vue'
import SectionHeader from '~/components/common/SectionHeader.vue'
import type { ControlLab } from '~/graphql/types'
import type { LabPreset } from '~/services/control.service'

defineProps<{ labs: ControlLab[]; busy?: string | null }>()
const emit = defineEmits<{
  enabled: [slug: string, enabled: boolean]
  revealed: [slug: string, revealed: boolean]
  preset: [preset: LabPreset]
}>()
</script>

<template>
  <section data-test="labs-section">
    <SectionHeader
      icon="mdi-flask-outline"
      :title="$t('control.labs.title')"
      :count="labs.filter((l) => l.enabled).length"
    >
      <div class="d-flex align-center flex-wrap" style="gap: 8px">
        <span class="metric-label">{{ $t('control.labs.presets') }}</span>
        <v-btn
          size="small"
          variant="outlined"
          color="grey-darken-3"
          :loading="busy === 'preset:all'"
          :disabled="!!busy?.startsWith('preset:')"
          data-test="preset-all"
          @click="emit('preset', 'all')"
        >
          {{ $t('control.labs.presetAll') }}
        </v-btn>
        <v-btn
          size="small"
          variant="outlined"
          color="grey-darken-3"
          :loading="busy === 'preset:none'"
          :disabled="!!busy?.startsWith('preset:')"
          data-test="preset-none"
          @click="emit('preset', 'none')"
        >
          {{ $t('control.labs.presetNone') }}
        </v-btn>
      </div>
    </SectionHeader>
    <div class="table-card">
      <div class="table-scroll">
        <table class="ctf-table" data-test="labs-table">
          <thead>
            <tr>
              <th>{{ $t('control.labs.lab') }}</th>
              <th>{{ $t('control.labs.format') }}</th>
              <th>{{ $t('control.labs.enabled') }}</th>
              <th>{{ $t('control.labs.solution') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="lab in labs" :key="lab.slug" data-test="control-lab" :data-slug="lab.slug">
              <td>
                <div class="d-flex align-center" style="gap: 8px">
                  <NuxtLink
                    :to="`/labs/${lab.slug}`"
                    class="strong control-lab-link"
                    data-test="control-lab-link"
                  >
                    {{ lab.title }}
                  </NuxtLink>
                </div>
                <div class="mono control-slug">{{ lab.slug }}</div>
              </td>
              <td><FormatPill :format="lab.format" /></td>
              <td>
                <v-switch
                  :model-value="lab.enabled"
                  color="success"
                  density="compact"
                  hide-details
                  inset
                  :loading="busy === `enabled:${lab.slug}` ? 'success' : false"
                  :disabled="busy === `enabled:${lab.slug}`"
                  :aria-label="$t('control.labs.enabledLabel', { title: lab.title })"
                  data-test="lab-enabled"
                  @update:model-value="emit('enabled', lab.slug, !!$event)"
                />
              </td>
              <td>
                <v-switch
                  :model-value="lab.solutionRevealed"
                  color="accent"
                  density="compact"
                  hide-details
                  inset
                  :loading="busy === `revealed:${lab.slug}` ? 'accent' : false"
                  :disabled="busy === `revealed:${lab.slug}`"
                  :aria-label="$t('control.labs.solutionLabel', { title: lab.title })"
                  data-test="lab-revealed"
                  @update:model-value="emit('revealed', lab.slug, !!$event)"
                />
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </section>
</template>

<style scoped>
.control-lab-link {
  color: var(--accent-active);
  text-decoration: none;
}

.control-lab-link:hover {
  text-decoration: underline;
}

/* Keep the switch rows as compact as the other tables. */
.ctf-table :deep(.v-switch .v-selection-control) {
  min-height: 32px;
}

.ctf-table td {
  padding-top: 8px;
  padding-bottom: 8px;
}
</style>
