<script setup lang="ts">
import { controlPath, DEFAULT_CONTROL_SECTION } from '~/utils/controlSections'

// /control is where the facilitator lands after signing in; the sections live below it.
definePageMeta({ staffOnly: true })
await navigateTo(controlPath(DEFAULT_CONTROL_SECTION), { replace: true })
</script>

<template>
  <div />
</template>
