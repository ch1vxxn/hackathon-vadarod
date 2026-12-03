<script setup lang="ts">
import { money, type Message } from '../../api/types'
defineProps<{ data: Message<'forecast'>['data'] }>()

function sourceLabel(source: string) {
  if (source === 'user') return 'Данные пользователя'
  if (source.startsWith('document:')) return 'Банковский документ № ' + source.slice(9)
  return 'Черновик ' + source
}
</script>
<template>
  <section class="details">
    <span class="tag">{{ data.unknownExpenses?.length ? 'Предварительный прогноз' : 'Прогноз' }} до {{ data.until }}</span>
    <h3>{{ money(data.remaining, data.currency) }}</h3>
    <p v-if="data.unknownExpenses?.length">Остаток по учтённым операциям</p>
    <p v-else>{{ data.remaining.startsWith('-') ? 'Дефицит на конец периода' : 'Ожидаемый остаток' }}</p>
    <p v-if="data.firstDeficit">
      Первый дефицит {{ data.firstDeficit.date }} ·
      {{ money(data.firstDeficit.amount, data.currency) }}
    </p>
    <dl>
      <template v-if="data.account">
        <dt>Счёт</dt>
        <dd>{{ data.account }}</dd>
      </template>
      <dt>Баланс на {{ data.asOf.replace('T', ' ').replace(/:\d{2}(\.\d+)?(?=[+Z-]|$)/, '') }}</dt>
      <dd>{{ money(data.balance, data.currency) }}</dd>
      <template v-for="(item, i) in data.items" :key="i">
        <dt>
          {{ item.date }} · {{ item.label || 'Списание' }}
          <small> {{ item.estimated ? 'Оценка · ' : '' }}{{ sourceLabel(item.source) }} </small>
        </dt>
        <dd>{{ money(item.amount, data.currency) }}</dd>
      </template>
    </dl>
    <p>
      {{
        data.commission === null
          ? 'Комиссия неизвестна.'
          : 'Комиссия · ' + money(data.commission, data.currency)
      }}
    </p>
    <template v-if="data.unknownExpenses?.length">
      <h4>Неучтённые расходы</h4>
      <ul>
        <li v-for="expense in data.unknownExpenses" :key="expense">{{ expense }}</li>
      </ul>
    </template>
    <section v-if="data.incomeScenario" aria-label="Прогноз с поступлениями">
      <h4>Если поступления придут</h4>
      <dl>
        <template v-for="(item, i) in data.incomeScenario.items" :key="i">
          <dt>{{ item.date }} · {{ item.label || 'Поступление' }}</dt>
          <dd>{{ money(item.amount, data.currency) }}</dd>
        </template>
        <dt>Итоговый остаток</dt>
        <dd>{{ money(data.incomeScenario.remaining, data.currency) }}</dd>
      </dl>
      <p v-if="data.incomeScenario.firstDeficit">
        Первый дефицит {{ data.incomeScenario.firstDeficit.date }} ·
        {{ money(data.incomeScenario.firstDeficit.amount, data.currency) }}
      </p>
    </section>
    <p v-for="a in data.assumptions" :key="a">{{ a }}</p>
  </section>
</template>

<style scoped>
dt small {
  display: block;
  overflow-wrap: anywhere;
}
</style>
