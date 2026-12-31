<script setup lang="ts">
// Room display for /leaderboard?projector=1: no app bar and no navigation drawer.
import ConnectionAlert from '~/components/layout/ConnectionAlert.vue'
</script>

<template>
  <v-main class="projector-layout">
    <ConnectionAlert />
    <slot />
  </v-main>
</template>

<style scoped>
.projector-layout {
  background: #ffffff;
  min-height: 100vh;
}
</style>
