<script setup lang="ts">
import { ref } from 'vue'
import { useRoute } from 'vue-router'
import AppBar from '~/components/layout/AppBar.vue'
import ConnectionAlert from '~/components/layout/ConnectionAlert.vue'
import NavDrawer from '~/components/layout/NavDrawer.vue'
import { useSession } from '~/composables/useSession'

const route = useRoute()
const { event, team, isStaff, fetchedAt } = useSession()
// null lets Vuetify choose: open on desktop, closed (temporary) on mobile.
const drawer = ref<boolean | null>(null)
</script>

<template>
  <AppBar
    :event="event"
    :team="team"
    :is-staff="isStaff"
    :sync-key="fetchedAt"
    show-menu
    @toggle-drawer="drawer = !drawer"
  />
  <NavDrawer v-model="drawer" :is-staff="isStaff" :current-path="route.path" :team="team" />
  <v-main>
    <ConnectionAlert />
    <slot />
  </v-main>
</template>
