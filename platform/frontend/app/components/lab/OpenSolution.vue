<script setup lang="ts">
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import ConfirmDialog from '~/components/common/ConfirmDialog.vue'
import type { Lab } from '~/graphql/types'
import { useServices } from '~/services'

// A team opens the solution itself keeps its points, and can earn no more on the lab.
const props = defineProps<{ lab: Pick<Lab, 'slug' | 'teamPoints'> }>()
const emit = defineEmits<{ opened: [] }>()
const { t } = useI18n()

const confirmOpen = ref(false)
const loading = ref(false)
const errorText = ref<string | null>(null)

async function open() {
  loading.value = true
  errorText.value = null
  try {
    const payload = await useServices().labs.openSolution(props.lab.slug)
    if (payload.ok) emit('opened')
    else errorText.value = payload.message || t('errors.generic')
  } catch {
    errorText.value = t('errors.network')
  } finally {
    loading.value = false
    confirmOpen.value = false
  }
}
</script>

<template>
  <section class="ctf-card" data-test="open-solution">
    <div class="section-title mb-2">{{ $t('lab.solution') }}</div>
    <p class="open-solution__help mb-4">{{ $t('lab.openSolution.help') }}</p>
    <v-btn
      variant="outlined"
      color="error"
      prepend-icon="mdi-eye-outline"
      data-test="open-solution-button"
      @click="confirmOpen = true"
    >
      {{ $t('lab.openSolution.button') }}
    </v-btn>
    <div v-if="errorText" class="open-solution__error mt-2" data-test="open-solution-error">
      {{ errorText }}
    </div>
    <ConfirmDialog
      v-model="confirmOpen"
      :title="$t('lab.openSolution.confirmTitle')"
      :confirm-label="$t('lab.openSolution.confirm')"
      confirm-color="error"
      :loading="loading"
      @confirm="open"
    >
      <v-alert type="warning" class="mb-3">{{ $t('lab.openSolution.warning') }}</v-alert>
      <p>
        <template v-if="lab.teamPoints > 0">
          {{ $t('lab.openSolution.keep', { points: lab.teamPoints }, lab.teamPoints) }}
        </template>
        {{ $t('lab.openSolution.final') }}
      </p>
    </ConfirmDialog>
  </section>
</template>

<style scoped>
.open-solution__help {
  font-size: 13.5px;
  color: var(--text-secondary);
}

.open-solution__error {
  font-size: 12.5px;
  font-weight: 600;
  color: #b91c1c;
}
</style>
