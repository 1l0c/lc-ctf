<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { Base64Error, base64Decode, base64Encode } from '~/utils/toolbox/base64'
import { toHexSpaced } from '~/utils/toolbox/bytes'
import ToolError from './ToolError.vue'
import ToolOutput from './ToolOutput.vue'

const { t } = useI18n()
const mode = ref<'encode' | 'decode'>('encode')
const input = ref('')
const urlSafe = ref(false)

const result = computed<{ value: string; note?: string } | { error: string } | null>(() => {
  if (!input.value) return null
  if (mode.value === 'encode')
    return { value: base64Encode(input.value, { urlSafe: urlSafe.value }) }
  try {
    const { bytes, text } = base64Decode(input.value)
    if (text !== null) return { value: text }
    return { value: toHexSpaced(bytes), note: t('toolbox.base64.binary', { count: bytes.length }) }
  } catch (err) {
    if (err instanceof Base64Error && err.code === 'bad_char' && err.position !== undefined) {
      return { error: t('toolbox.base64.badChar', { position: err.position + 1 }) }
    }
    return { error: t('toolbox.base64.badLength') }
  }
})
</script>

<template>
  <div data-test="base64-tool">
    <div class="d-flex align-center flex-wrap mb-3" style="gap: 12px">
      <v-btn-toggle v-model="mode" mandatory density="compact" variant="outlined" divided>
        <v-btn value="encode" data-test="mode-encode">{{ $t('toolbox.encode') }}</v-btn>
        <v-btn value="decode" data-test="mode-decode">{{ $t('toolbox.decode') }}</v-btn>
      </v-btn-toggle>
      <v-checkbox
        v-if="mode === 'encode'"
        v-model="urlSafe"
        :label="$t('toolbox.base64.urlSafe')"
        density="compact"
        hide-details
        color="accent"
        data-test="url-safe"
      />
    </div>
    <v-textarea
      v-model="input"
      :label="mode === 'encode' ? $t('toolbox.textInput') : $t('toolbox.base64.input')"
      rows="3"
      auto-grow
      variant="outlined"
      density="compact"
      class="mono-input"
      spellcheck="false"
      hide-details
      data-test="tool-input"
    />
    <p v-if="mode === 'decode'" class="tool-help mt-1">{{ $t('toolbox.base64.decodeHelp') }}</p>
    <div class="mt-3">
      <ToolError v-if="result && 'error' in result" :text="result.error" />
      <ToolOutput
        v-else-if="result"
        :label="$t('toolbox.output')"
        :value="result.value"
        :note="result.note"
      />
    </div>
  </div>
</template>
