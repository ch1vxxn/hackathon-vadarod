<script setup lang="ts">
import { money, type Message } from '../../api/types'
import ReplyText from '../ReplyText.vue'

defineProps<{ text: string; data: Message<'clarification'>['data']; canChoose?: boolean; visibleUntil?: number }>()
defineEmits<{ choose: [text: string] }>()
</script>
<template>
  <p class="question">
    <ReplyText :text="data.payrollOptions?.length ? (text.split('\n')[0] ?? '') : text" :visible-until="visibleUntil" />
  </p>
  <section
    v-if="data.accounts?.length || data.candidates?.length || data.items?.length || data.payrollOptions?.length"
    class="details"
    aria-label="Варианты для уточнения"
  >
    <ul class="choices">
      <li v-for="option in data.payrollOptions" :key="option.value">
        <button v-if="canChoose" type="button" @click="$emit('choose', option.value)">
          {{ option.label }}
        </button>
        <span v-else>{{ option.label }}</span>
      </li>
      <li v-for="account in data.accounts" :key="account">
        <button v-if="canChoose" type="button" @click="$emit('choose', account)">
          {{ account }}
        </button>
        <span v-else>{{ account }}</span>
        <small v-if="account === data.suggestedAccount">Счёт из исходного платежа</small>
      </li>
      <li v-for="candidate in data.candidates" :key="candidate.unp">
        <button v-if="canChoose" type="button" @click="$emit('choose', 'УНП ' + candidate.unp)">
          {{ candidate.name }} · УНП {{ candidate.unp }}
        </button>
        <span v-else>{{ candidate.name }} · УНП {{ candidate.unp }}</span>
      </li>
      <li v-for="item in data.items" :key="item.documentId">
        <button
          v-if="canChoose"
          type="button"
          @click="$emit('choose', 'Документ ' + item.documentId)"
        >
          Документ № {{ item.documentId }} · {{ item.date }} ·
          {{ money(item.amount, item.currency) }}
        </button>
        <span v-else>
          Документ № {{ item.documentId }} · {{ item.date }} ·
          {{ money(item.amount, item.currency) }}
        </span>
        <small>{{ item.purpose }}</small>
      </li>
    </ul>
  </section>
</template>

<style scoped>
.question {
  white-space: pre-line;
  overflow-wrap: anywhere;
}
.choices {
  display: grid;
  gap: 8px;
  list-style: none;
  padding: 0;
  margin: 0;
}
.choices button {
  border: 1px solid var(--line);
  border-radius: 8px;
  padding: 5px 8px;
  text-align: left;
  cursor: pointer;
}
.choices :is(button, span, small) {
  overflow-wrap: anywhere;
}
.choices small {
  display: block;
}
</style>
