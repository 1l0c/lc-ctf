<script setup lang="ts">
import { computed, ref } from 'vue'
import { nowTimestamp, parseDate, parseTimestamp } from '~/utils/toolbox/timestamp'
import ToolError from './ToolError.vue'
import ToolOutput from './ToolOutput.vue'

// Accepts a Unix timestamp (seconds or milliseconds) or a date, and shows both forms.
const input = ref('')

const result = computed(() => {
  const text = input.value.trim()
  if (!text) return null
  return parseTimestamp(text) ?? parseDate(text) ?? 'invalid'
})

function now() {
  input.value = String(nowTimestamp().seconds)
}
</script>

<template>
  <div data-test="timestamp-tool">
    <div class="d-flex align-start" style="gap: 8px">
      <v-text-field
        v-model="input"
        :label="$t('toolbox.timestamp.input')"
        class="mono-input"
        spellcheck="false"
        hide-details
        data-test="tool-input"
      />
      <v-btn variant="outlined" color="grey-darken-3" height="40" data-test="now" @click="now">
        {{ $t('toolbox.timestamp.now') }}
      </v-btn>
    </div>
    <p class="tool-help mt-1">{{ $t('toolbox.timestamp.help') }}</p>
    <div class="mt-3">
      <ToolError v-if="result === 'invalid'" :text="$t('toolbox.timestamp.invalid')" />
      <div v-else-if="result" class="d-flex flex-column" style="gap: 8px">
        <ToolOutput
          :label="$t('toolbox.timestamp.seconds')"
          :value="String(result.seconds)"
          :note="result.fromMilliseconds ? $t('toolbox.timestamp.readAsMs') : null"
          data-field="seconds"
        />
        <ToolOutput
          :label="$t('toolbox.timestamp.milliseconds')"
          :value="String(result.milliseconds)"
          data-field="milliseconds"
        />
        <ToolOutput :label="$t('toolbox.timestamp.utc')" :value="result.iso" data-field="utc" />
        <ToolOutput
          :label="$t('toolbox.timestamp.local')"
          :value="result.local"
          data-field="local"
        />
      </div>
    </div>
  </div>
</template>
