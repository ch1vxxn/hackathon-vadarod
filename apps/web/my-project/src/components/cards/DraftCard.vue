<script setup lang="ts">
import { money, type Draft } from '../../api/types'
defineProps<{ data: Draft }>()
</script>
<template>
  <section class="details">
    <span class="tag">Симуляция · Черновик v{{ data.version }}</span>
    <h3>{{ money(data.amount, data.currency) }}</h3>
    <dl>
      <dt>Счёт списания</dt>
      <dd>{{ data.payerAccount }}</dd>
      <dt>Получатель</dt>
      <dd>{{ data.recipientName }}</dd>
      <dt>IBAN</dt>
      <dd>{{ data.recipientAccount }}</dd>
      <dt>Назначение</dt>
      <dd>{{ data.purpose }}</dd>
      <dt>Комиссия</dt>
      <dd>{{ data.commission === null ? 'Неизвестна' : money(data.commission, data.currency) }}</dd>
    </dl>
  </section>
</template>
