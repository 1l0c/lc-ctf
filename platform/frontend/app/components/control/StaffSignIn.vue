<script setup lang="ts">
import EmptyState from '~/components/common/EmptyState.vue'

/** Django admin login; Django sends the facilitator back to /control afterwards. */
const STAFF_LOGIN_URL = '/admin/login/?next=/control'
</script>

<template>
  <EmptyState
    icon="mdi-lock-outline"
    :title="$t('control.signIn.title')"
    :text="$t('control.signIn.text')"
    data-test="staff-sign-in"
  >
    <v-btn
      variant="elevated"
      color="accent"
      :href="STAFF_LOGIN_URL"
      prepend-icon="mdi-login"
      data-test="staff-sign-in-link"
    >
      {{ $t('control.signIn.button') }}
    </v-btn>
  </EmptyState>
</template>
