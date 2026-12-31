<script setup lang="ts">
import AppBar from '~/components/layout/AppBar.vue'
import ConnectionAlert from '~/components/layout/ConnectionAlert.vue'
import { useSession } from '~/composables/useSession'

const { event, team, isStaff, fetchedAt } = useSession()
</script>

<template>
  <AppBar :event="event" :team="team" :is-staff="isStaff" :sync-key="fetchedAt" />
  <v-main>
    <ConnectionAlert />
    <slot />
  </v-main>
</template>
