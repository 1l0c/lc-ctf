<script setup lang="ts">
import { onMounted } from 'vue'
import { usePolling } from '~/composables/usePolling'
import { useSession } from '~/composables/useSession'

const config = useRuntimeConfig()
const session = useSession()

// The shell polls the event timer and the viewer's team/score; pages poll their own data.
const poller = usePolling(() => session.refresh(), Number(config.public.pollIntervalMs) || 5000, {
  immediate: false,
})
onMounted(() => poller.start())
</script>

<template>
  <v-app>
    <NuxtLayout>
      <NuxtPage />
    </NuxtLayout>
  </v-app>
</template>
