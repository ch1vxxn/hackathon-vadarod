<script setup lang="ts">
import { money, type Message } from '../../api/types'
defineProps<{ data: Message<'forecast'>['data'] }>()
</script>
<template>
  <section class="details">
    <span class="tag">Прогноз до {{ data.until }}</span>
    <h3>{{ money(data.remaining, data.currency) }}</h3>
    <p>{{ data.remaining.startsWith('-') ? 'Дефицит на конец периода' : 'Ожидаемый остаток' }}</p>
    <dl>
      <dt>Баланс на {{ data.asOf.slice(0, 10) }}</dt>
      <dd>{{ money(data.balance, data.currency) }}</dd>
      <template v-for="(item, i) in data.items" :key="i"
        ><dt>{{ item.date }} · {{ item.source }}</dt>
        <dd>{{ money(item.amount, data.currency) }}</dd></template
      >
    </dl>
    <p v-if="data.commission === null">Комиссия неизвестна.</p>
    <p v-for="a in data.assumptions" :key="a">{{ a }}</p>
  </section>
</template>
