<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useSession } from '~/composables/useSession'
import { useServices } from '~/services'
import { copyText } from '~/utils/clipboard'
import type { TeamPayload } from '~/graphql/types'

definePageMeta({ layout: 'minimal' })

const { t } = useI18n()
useHead({ title: () => t('join.title') })

const session = useSession()
const team = session.team

const teamName = ref('')
const joinCode = ref('')
// Most participants arrive with a code, so the join form is shown first.
const mode = ref<'join' | 'create'>('join')
const busy = ref<'create' | 'join' | null>(null)
const createError = ref<string | null>(null)
const joinError = ref<string | null>(null)
const justCreated = ref(false)
const copied = ref(false)

const NAME_MAX = 40
const nameRules = [
  (v: string) => !!v.trim() || t('join.errors.nameRequired'),
  (v: string) => v.trim().length <= NAME_MAX || t('join.errors.nameTooLong', { max: NAME_MAX }),
]
const canCreate = computed(
  () => !busy.value && !!teamName.value.trim() && teamName.value.trim().length <= NAME_MAX,
)
const canJoin = computed(() => !busy.value && !!joinCode.value.trim())

async function handle(
  kind: 'create' | 'join',
  call: () => Promise<TeamPayload>,
  setError: (m: string | null) => void,
) {
  busy.value = kind
  setError(null)
  try {
    const payload = await call()
    if (payload.ok && payload.team) {
      session.setTeam(payload.team)
      justCreated.value = kind === 'create'
      if (kind === 'join') await navigateTo('/')
      void session.refresh().catch(() => undefined)
    } else {
      setError(payload.message || t('errors.generic'))
    }
  } catch {
    setError(t('errors.network'))
  } finally {
    busy.value = null
  }
}

function create() {
  if (!canCreate.value) return
  void handle(
    'create',
    () => useServices().team.createTeam(teamName.value.trim()),
    (m) => (createError.value = m),
  )
}

function join() {
  if (!canJoin.value) return
  void handle(
    'join',
    () => useServices().team.joinTeam(joinCode.value.trim()),
    (m) => (joinError.value = m),
  )
}

async function copyCode() {
  if (!team.value?.joinCode) return
  // navigator.clipboard only exists on secure origins; copyText() falls back on plain http.
  copied.value = await copyText(team.value.joinCode)
  if (copied.value) setTimeout(() => (copied.value = false), 2000)
}
</script>

<template>
  <div class="page-container join-page">
    <template v-if="team">
      <div class="ctf-card join-card mx-auto" data-test="team-ready">
        <div class="d-flex align-center mb-3" style="gap: 12px">
          <v-avatar size="44" color="#e0f2fe">
            <v-icon color="#0081ba" icon="mdi-account-group-outline" />
          </v-avatar>
          <div style="min-width: 0">
            <div class="page-subtitle">
              {{ justCreated ? $t('join.createdTitle') : $t('join.memberTitle') }}
            </div>
            <div class="page-title join-card__team">{{ team.name }}</div>
          </div>
        </div>
        <template v-if="team.joinCode">
          <div class="metric-label mb-2">{{ $t('join.codeLabel') }}</div>
          <div class="join-code mb-2" data-test="join-code">
            <span class="mono">{{ team.joinCode }}</span>
            <v-btn
              variant="text"
              size="small"
              :prepend-icon="copied ? 'mdi-check' : 'mdi-content-copy'"
              @click="copyCode"
            >
              {{ copied ? $t('join.copied') : $t('join.copy') }}
            </v-btn>
          </div>
          <p class="page-subtitle mb-4">{{ $t('join.codeHelp') }}</p>
        </template>
        <v-btn variant="elevated" color="accent" to="/" append-icon="mdi-arrow-right">
          {{ $t('join.goToLabs') }}
        </v-btn>
      </div>
    </template>

    <template v-else>
      <div class="text-center mb-6">
        <h1 class="page-title">{{ $t('join.title') }}</h1>
        <p class="page-subtitle mt-1">{{ $t('join.subtitle') }}</p>
      </div>
      <form
        v-if="mode === 'join'"
        class="ctf-card join-card mx-auto"
        data-test="join-form"
        @submit.prevent="join"
      >
        <div class="section-title mb-1">{{ $t('join.joinTitle') }}</div>
        <p class="page-subtitle mb-4">{{ $t('join.joinText') }}</p>
        <v-text-field
          v-model="joinCode"
          :label="$t('join.codeInputLabel')"
          autocomplete="off"
          spellcheck="false"
          autofocus
          class="mono"
          data-test="join-code-input"
        />
        <v-alert v-if="joinError" type="error" class="mb-3" data-test="join-error">
          {{ joinError }}
        </v-alert>
        <v-btn
          type="submit"
          variant="elevated"
          color="accent"
          block
          :loading="busy === 'join'"
          :disabled="!canJoin"
          data-test="join-submit"
        >
          {{ $t('join.joinButton') }}
        </v-btn>
        <div class="join-switch">
          <span class="page-subtitle">{{ $t('join.noTeamYet') }}</span>
          <v-btn
            variant="outlined"
            size="small"
            :disabled="!!busy"
            data-test="show-create"
            @click="mode = 'create'"
          >
            {{ $t('join.createTitle') }}
          </v-btn>
        </div>
      </form>

      <form
        v-else
        class="ctf-card join-card mx-auto"
        data-test="create-form"
        @submit.prevent="create"
      >
        <div class="section-title mb-1">{{ $t('join.createTitle') }}</div>
        <p class="page-subtitle mb-4">{{ $t('join.createText') }}</p>
        <v-text-field
          v-model="teamName"
          :label="$t('join.nameLabel')"
          :rules="nameRules"
          :counter="NAME_MAX"
          autocomplete="off"
          autofocus
          data-test="team-name-input"
        />
        <v-alert v-if="createError" type="error" class="mb-3" data-test="create-error">
          {{ createError }}
        </v-alert>
        <v-btn
          type="submit"
          variant="elevated"
          color="accent"
          block
          :loading="busy === 'create'"
          :disabled="!canCreate"
          data-test="create-submit"
        >
          {{ $t('join.createButton') }}
        </v-btn>
        <div class="join-switch">
          <span class="page-subtitle">{{ $t('join.haveCode') }}</span>
          <v-btn
            variant="outlined"
            size="small"
            :disabled="!!busy"
            data-test="show-join"
            @click="mode = 'join'"
          >
            {{ $t('join.joinTitle') }}
          </v-btn>
        </div>
      </form>
    </template>
  </div>
</template>

<style scoped>
.join-page {
  max-width: 960px;
}

.join-card {
  max-width: 520px;
}

.join-switch {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 16px;
  padding-top: 16px;
  border-top: 1px solid var(--border-subtle, #e2e8f0);
}

.join-card__team {
  overflow-wrap: anywhere;
}

.join-code {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 16px;
  background: var(--bg-canvas);
  border: 1px dashed var(--border-strong);
  border-radius: 8px;
  font-size: 22px;
  font-weight: 600;
  letter-spacing: 0.08em;
  color: var(--text-primary);
}
</style>
