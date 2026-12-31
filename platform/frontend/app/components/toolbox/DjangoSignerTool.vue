<script setup lang="ts">
import { computed, onMounted, ref, shallowRef, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import {
  DEFAULT_SALT,
  djangoDumps,
  djangoLoads,
  PythonJsonError,
  type LoadsResult,
} from '~/utils/toolbox/djangoSigner'
import ToolError from './ToolError.vue'
import ToolOutput from './ToolOutput.vue'

// django.core.signing.dumps() / loads() with the defaults (TimestampSigner, HMAC-SHA256, JSON).
// Runs in the browser only; the key never leaves the page.
const { t } = useI18n()
const mode = ref<'sign' | 'verify'>('sign')
const key = ref('')
const salt = ref(DEFAULT_SALT)
const payload = ref('')
const timestampText = ref('')
const token = ref('')

function nowSeconds(): string {
  return String(Math.floor(Date.now() / 1000))
}

onMounted(() => {
  timestampText.value = nowSeconds()
})

function isoOf(seconds: number): string | null {
  const date = new Date(seconds * 1000)
  return Number.isNaN(date.getTime()) ? null : date.toISOString().replace('.000Z', 'Z')
}

const signed = computed<{ token: string; serialized: string } | { error: string } | null>(() => {
  if (!payload.value.trim()) return null
  if (!key.value) return { error: t('toolbox.djangoSigner.keyRequired') }
  const ts = timestampText.value.trim()
  if (!/^-?\d{1,15}$/.test(ts)) return { error: t('toolbox.djangoSigner.badTimestamp') }
  try {
    return djangoDumps({ json: payload.value, key: key.value, salt: salt.value, timestamp: +ts })
  } catch (err) {
    if (err instanceof PythonJsonError) {
      return {
        error: t('toolbox.djangoSigner.invalidJson', {
          message: err.message,
          position: err.position + 1,
        }),
      }
    }
    return { error: t('toolbox.djangoSigner.signFailed') }
  }
})

const verified = shallowRef<LoadsResult | null>(null)
let request = 0

watch(
  [mode, token, key, salt],
  async () => {
    const id = ++request
    if (mode.value !== 'verify' || !token.value.trim()) {
      verified.value = null
      return
    }
    const result = await djangoLoads(token.value, key.value, salt.value)
    if (id === request) verified.value = result
  },
  { immediate: true },
)

const loadsError = computed(() => {
  switch (verified.value?.error) {
    case 'no_separator':
      return t('toolbox.djangoSigner.errors.noSeparator')
    case 'no_timestamp':
      return t('toolbox.djangoSigner.errors.noTimestamp')
    case 'bad_timestamp':
      return t('toolbox.djangoSigner.errors.badTimestamp')
    case 'bad_base64':
      return t('toolbox.djangoSigner.errors.badBase64')
    default:
      return null
  }
})

const prettyPayload = computed(() => {
  const text = verified.value?.payload
  if (text == null) return null
  try {
    return JSON.stringify(JSON.parse(text), null, 2)
  } catch {
    return null
  }
})
</script>

<template>
  <div data-test="django-signer-tool">
    <div class="d-flex align-center flex-wrap mb-3" style="gap: 12px">
      <v-btn-toggle v-model="mode" mandatory density="compact" variant="outlined" divided>
        <v-btn value="sign" data-test="mode-sign">{{ t('toolbox.djangoSigner.sign') }}</v-btn>
        <v-btn value="verify" data-test="mode-verify">{{ t('toolbox.djangoSigner.verify') }}</v-btn>
      </v-btn-toggle>
    </div>

    <v-row dense>
      <v-col cols="12" md="6">
        <v-text-field
          v-model="key"
          :label="t('toolbox.djangoSigner.key')"
          class="mono-input"
          spellcheck="false"
          autocomplete="off"
          hide-details
          data-test="signer-key"
        />
      </v-col>
      <v-col cols="12" md="6">
        <v-text-field
          v-model="salt"
          :label="t('toolbox.djangoSigner.salt')"
          class="mono-input"
          spellcheck="false"
          hide-details
          data-test="signer-salt"
        />
      </v-col>
    </v-row>
    <p class="tool-help mt-1">{{ t('toolbox.djangoSigner.saltHelp') }}</p>

    <template v-if="mode === 'sign'">
      <v-textarea
        v-model="payload"
        :label="t('toolbox.djangoSigner.payload')"
        rows="3"
        auto-grow
        variant="outlined"
        density="compact"
        class="mono-input mt-3"
        spellcheck="false"
        hide-details
        data-test="signer-payload"
      />
      <div class="d-flex align-start mt-3" style="gap: 8px">
        <v-text-field
          v-model="timestampText"
          :label="t('toolbox.djangoSigner.timestamp')"
          class="mono-input"
          spellcheck="false"
          hide-details
          data-test="signer-timestamp"
        />
        <v-btn
          variant="outlined"
          color="grey-darken-3"
          height="40"
          data-test="signer-now"
          @click="timestampText = nowSeconds()"
        >
          {{ t('toolbox.djangoSigner.now') }}
        </v-btn>
      </div>
      <p class="tool-help mt-1">{{ t('toolbox.djangoSigner.signHelp') }}</p>
      <div class="mt-3 d-flex flex-column" style="gap: 8px">
        <ToolError v-if="signed && 'error' in signed" :text="signed.error" />
        <template v-else-if="signed">
          <ToolOutput
            :label="t('toolbox.djangoSigner.token')"
            :value="signed.token"
            data-field="token"
          />
          <ToolOutput
            :label="t('toolbox.djangoSigner.serialized')"
            :value="signed.serialized"
            :note="t('toolbox.djangoSigner.serializedNote')"
            data-field="serialized"
          />
        </template>
      </div>
    </template>

    <template v-else>
      <v-textarea
        v-model="token"
        :label="t('toolbox.djangoSigner.tokenInput')"
        rows="2"
        auto-grow
        variant="outlined"
        density="compact"
        class="mono-input mt-3"
        spellcheck="false"
        hide-details
        data-test="signer-token"
      />
      <div v-if="verified" class="mt-3 d-flex flex-column" style="gap: 8px">
        <div class="d-flex align-center flex-wrap" style="gap: 8px" data-test="signature-status">
          <span v-if="verified.valid" class="pill pill--done" data-valid="true">
            {{ t('toolbox.djangoSigner.signatureValid') }}
          </span>
          <span v-else class="pill pill--danger" data-valid="false">
            {{ key ? t('toolbox.djangoSigner.signatureInvalid') : t('toolbox.djangoSigner.noKey') }}
          </span>
        </div>
        <ToolError v-if="loadsError" :text="loadsError" />
        <ToolOutput
          v-if="verified.payload !== null"
          :label="t('toolbox.djangoSigner.payloadOutput')"
          :value="verified.payload"
          :note="verified.compressed ? t('toolbox.djangoSigner.compressed') : null"
          data-field="payload"
        />
        <ToolError
          v-else-if="verified.compressed && !loadsError"
          :text="t('toolbox.djangoSigner.inflateFailed')"
        />
        <ToolOutput
          v-if="prettyPayload && prettyPayload !== verified.payload"
          :label="t('toolbox.djangoSigner.formatted')"
          :value="prettyPayload"
          data-field="formatted"
        />
        <ToolOutput
          v-if="verified.timestamp !== null"
          :label="t('toolbox.djangoSigner.timestampOutput')"
          :value="String(verified.timestamp)"
          :note="isoOf(verified.timestamp)"
          data-field="timestamp"
        />
      </div>
    </template>
  </div>
</template>
