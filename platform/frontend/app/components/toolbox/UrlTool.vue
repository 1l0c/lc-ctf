<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { urlDecode, urlEncode } from '~/utils/toolbox/urlcodec'
import ToolError from './ToolError.vue'
import ToolOutput from './ToolOutput.vue'

const { t } = useI18n()
const mode = ref<'encode' | 'decode'>('encode')
const input = ref('')
const plus = ref(false)

const result = computed<{ value: string } | { error: string } | null>(() => {
  if (!input.value) return null
  const options = { plusForSpace: plus.value }
  if (mode.value === 'encode') return { value: urlEncode(input.value, options) }
  try {
    return { value: urlDecode(input.value, options) }
  } catch {
    return { error: t('toolbox.url.badEscape') }
  }
})
</script>

<template>
  <div data-test="url-tool">
    <div class="d-flex align-center flex-wrap mb-3" style="gap: 12px">
      <v-btn-toggle v-model="mode" mandatory density="compact" variant="outlined" divided>
        <v-btn value="encode" data-test="mode-encode">{{ $t('toolbox.encode') }}</v-btn>
        <v-btn value="decode" data-test="mode-decode">{{ $t('toolbox.decode') }}</v-btn>
      </v-btn-toggle>
      <v-checkbox
        v-model="plus"
        :label="$t('toolbox.url.plus')"
        density="compact"
        hide-details
        color="accent"
        data-test="plus-space"
      />
    </div>
    <v-textarea
      v-model="input"
      :label="$t('toolbox.textInput')"
      rows="3"
      auto-grow
      variant="outlined"
      density="compact"
      class="mono-input"
      spellcheck="false"
      hide-details
      data-test="tool-input"
    />
    <div class="mt-3">
      <ToolError v-if="result && 'error' in result" :text="result.error" />
      <ToolOutput v-else-if="result" :label="$t('toolbox.output')" :value="result.value" />
    </div>
  </div>
</template>
