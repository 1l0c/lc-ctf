<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { formatJson } from '~/utils/toolbox/json'
import ToolError from './ToolError.vue'
import ToolOutput from './ToolOutput.vue'

const { t } = useI18n()
const input = ref('')
const indent = ref<'2' | '4' | 'minify'>('2')

const result = computed(() => {
  if (!input.value.trim()) return null
  return formatJson(input.value, indent.value === 'minify' ? 'minify' : Number(indent.value))
})
</script>

<template>
  <div data-test="json-tool">
    <div class="d-flex align-center flex-wrap mb-3" style="gap: 12px">
      <v-btn-toggle v-model="indent" mandatory density="compact" variant="outlined" divided>
        <v-btn value="2" data-test="indent-2">{{ $t('toolbox.json.indent', { n: 2 }) }}</v-btn>
        <v-btn value="4" data-test="indent-4">{{ $t('toolbox.json.indent', { n: 4 }) }}</v-btn>
        <v-btn value="minify" data-test="minify">{{ $t('toolbox.json.minify') }}</v-btn>
      </v-btn-toggle>
    </div>
    <v-textarea
      v-model="input"
      :label="$t('toolbox.json.input')"
      rows="4"
      auto-grow
      variant="outlined"
      density="compact"
      class="mono-input"
      spellcheck="false"
      hide-details
      data-test="tool-input"
    />
    <div class="mt-3">
      <ToolError
        v-if="result && !result.ok"
        :text="t('toolbox.json.invalid', { message: result.message })"
      />
      <ToolOutput v-else-if="result" :label="$t('toolbox.output')" :value="result.output" />
    </div>
  </div>
</template>
