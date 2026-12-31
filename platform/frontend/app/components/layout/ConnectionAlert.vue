<script setup lang="ts">
import { ref } from 'vue'
import { useSession } from '~/composables/useSession'

const { error, refresh } = useSession()
const retrying = ref(false)

async function retry() {
  retrying.value = true
  try {
    await refresh()
  } catch {
    // The alert stays visible while the error is set.
  } finally {
    retrying.value = false
  }
}
</script>

<template>
  <div v-if="error" class="px-8 pt-4">
    <v-alert type="error" data-test="connection-alert">
      <div class="d-flex align-center flex-wrap" style="gap: 12px">
        <span>{{ $t('errors.connection') }}</span>
        <v-spacer />
        <v-btn size="small" variant="outlined" :loading="retrying" @click="retry">
          {{ $t('common.retry') }}
        </v-btn>
      </div>
    </v-alert>
  </div>
</template>
