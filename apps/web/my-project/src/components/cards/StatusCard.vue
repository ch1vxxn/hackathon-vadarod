<script setup lang="ts">
import type { Message } from '../../api/types'
defineProps<{ data: Message<'payment_status'>['data'] }>()
const labels: Record<string, string> = {
  accepted: 'Принят банком',
  executed: 'Исполнен',
  rejected: 'Отклонён',
  cancelled: 'Отменён',
  processing: 'Уточняем статус',
}
</script>
<template>
  <div class="details">
    <span class="tag">Симуляция</span>
    <h3>{{ labels[data.status] ?? data.status }}</h3>
    <small v-if="data.documentId">Документ № {{ data.documentId }}</small>
  </div>
</template>
