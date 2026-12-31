<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import LeaderboardBoard from '~/components/leaderboard/LeaderboardBoard.vue'

// The layout follows ?projector=1: the projector layout hides the app bar and the drawer.
definePageMeta({ layout: false })

const { t } = useI18n()
useHead({ title: () => t('leaderboard.title') })

const config = useRuntimeConfig()
const route = useRoute()
const router = useRouter()
const projector = computed(() => route.query.projector === '1')

function setProjector(on: boolean) {
  const query = { ...route.query }
  if (on) query.projector = '1'
  else delete query.projector
  void router.replace({ query })
}
</script>

<template>
  <NuxtLayout :name="projector ? 'projector' : 'default'">
    <LeaderboardBoard
      :projector="projector"
      :poll-interval-ms="Number(config.public.pollIntervalMs) || 5000"
      @toggle-projector="setProjector"
    />
  </NuxtLayout>
</template>
