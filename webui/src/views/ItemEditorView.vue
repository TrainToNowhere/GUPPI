<script setup>
import {computed} from 'vue'
import {store} from '../store.js'
import ItemDialog from '../components/ItemDialog.vue'
import AppointmentDialog from '../components/AppointmentDialog.vue'

defineProps({inline: Boolean})

// Appointments have their own editor (start/end, duration, recurrence),
// everything else uses the generic item editor.
const isAppointment = computed(() => {
  const dialog = store.dialog
  if (!dialog) return false
  return (dialog.item?.type || dialog.defaultType) === 'APPOINTMENT'
})
</script>

<template>
  <AppointmentDialog v-if="isAppointment" :inline="inline"/>
  <ItemDialog v-else :inline="inline"/>
</template>
