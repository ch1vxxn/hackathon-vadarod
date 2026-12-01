<script setup lang="ts">
import { money, type Message } from '../../api/types'
defineProps<{ data: Message<'search_result'>['data'] }>()
</script>
<template>
  <article v-for="i in data.items" :key="i.documentId" class="details">
    <span class="tag">{{ i.status }} · {{ i.date }}</span>
    <h3>{{ money(i.amount, i.currency) }}</h3>
    <p>{{ i.purpose }}</p>
    <small>Банковский документ № {{ i.documentId }}</small>
  </article>
</template>
