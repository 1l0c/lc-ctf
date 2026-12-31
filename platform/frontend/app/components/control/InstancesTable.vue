<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue'
import EmptyState from '~/components/common/EmptyState.vue'
import SectionHeader from '~/components/common/SectionHeader.vue'
import type { ControlInstance } from '~/graphql/types'
import { formatDuration } from '~/utils/time'

const props = defineProps<{
  instances: ControlInstance[]
  syncKey?: unknown
  busy?: string | null
}>()
const emit = defineEmits<{ stop: [instance: ControlInstance] }>()

// One shared ticker: each row counts down from the value of the last poll.
const syncedAt = ref(Date.now())
const now = ref(Date.now())
watch(
  () => [props.instances, props.syncKey],
  () => {
    syncedAt.value = Date.now()
    now.value = syncedAt.value
  },
)
const timer = setInterval(() => (now.value = Date.now()), 1000)
onBeforeUnmount(() => clearInterval(timer))

const remaining = (instance: ControlInstance) =>
  Math.max(0, instance.remainingSeconds - Math.floor((now.value - syncedAt.value) / 1000))
const key = (i: ControlInstance) => `instance:${i.labSlug}:${i.teamId}`
</script>

<template>
  <section data-test="instances-section">
    <SectionHeader
      icon="mdi-server-outline"
      :title="$t('control.instances.title')"
      :count="instances.length"
    />
    <EmptyState
      v-if="!instances.length"
      icon="mdi-server-off"
      :title="$t('control.instances.empty')"
    />
    <div v-else class="table-card">
      <div class="table-scroll">
        <table class="ctf-table" data-test="instances-table">
          <thead>
            <tr>
              <th>{{ $t('control.instances.lab') }}</th>
              <th>{{ $t('control.instances.team') }}</th>
              <th class="num">{{ $t('control.instances.port') }}</th>
              <th class="num">{{ $t('control.instances.remaining') }}</th>
              <th class="actions">
                <span class="sr-only">{{ $t('control.actions') }}</span>
              </th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="instance in instances"
              :key="key(instance)"
              data-test="control-instance"
              :data-slug="instance.labSlug"
              :data-team-id="instance.teamId"
            >
              <td class="mono nowrap">{{ instance.labSlug }}</td>
              <td class="strong control-name">{{ instance.teamName }}</td>
              <td class="num mono">{{ instance.port }}</td>
              <td class="num" data-test="instance-remaining">
                {{ formatDuration(remaining(instance)) }}
              </td>
              <td class="actions">
                <v-btn
                  size="small"
                  variant="outlined"
                  color="grey-darken-3"
                  prepend-icon="mdi-stop"
                  :loading="busy === key(instance)"
                  data-test="instance-stop"
                  @click="emit('stop', instance)"
                >
                  {{ $t('control.instances.stop') }}
                </v-btn>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </section>
</template>
