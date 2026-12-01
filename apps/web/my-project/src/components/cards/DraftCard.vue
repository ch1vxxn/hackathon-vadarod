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
      <template v-if="data.recipientUnp">
        <dt>УНП получателя</dt>
        <dd>{{ data.recipientUnp }}</dd>
      </template>
      <template v-if="data.recipientBic">
        <dt>БИК банка получателя</dt>
        <dd>{{ data.recipientBic }}</dd>
      </template>
      <dt>Назначение</dt>
      <dd>{{ data.purpose }}</dd>
      <dt>Комиссия</dt>
      <dd>{{ data.commission === null ? 'Неизвестна' : money(data.commission, data.currency) }}</dd>
      <template v-if="data.availableBalance !== undefined">
        <dt>Проверенный остаток</dt>
        <dd>{{ money(data.availableBalance, data.currency) }}</dd>
      </template>
      <template v-if="data.sourceDocumentId !== undefined">
        <dt>Исходный платёж</dt>
        <dd>Документ № {{ data.sourceDocumentId }}</dd>
      </template>
    </dl>
  </section>
</template>
