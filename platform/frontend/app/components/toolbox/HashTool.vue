<script setup lang="ts">
import { computed, ref } from 'vue'
import { HASH_ALGORITHMS, hashText } from '~/utils/toolbox/hash'
import ToolOutput from './ToolOutput.vue'

// Hashes the UTF-8 bytes of the text with a bundled implementation (no crypto.subtle, which is
// missing on plain-http origins and has no MD5).
const input = ref('')
const LABELS = { md5: 'MD5', sha1: 'SHA-1', sha256: 'SHA-256' } as const

const digests = computed(() =>
  HASH_ALGORITHMS.map((algorithm) => ({
    algorithm,
    label: LABELS[algorithm],
    value: hashText(algorithm, input.value),
  })),
)
</script>

<template>
  <div data-test="hash-tool">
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
    <p class="tool-help mt-1">{{ $t('toolbox.hash.help') }}</p>
    <div class="d-flex flex-column mt-3" style="gap: 8px">
      <ToolOutput
        v-for="digest in digests"
        :key="digest.algorithm"
        :label="digest.label"
        :value="digest.value"
        :data-algorithm="digest.algorithm"
      />
    </div>
  </div>
</template>
