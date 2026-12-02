<script setup lang="ts">
import type { Message } from '../../api/types'
defineProps<{ data: Message<'explanation'>['data']; trace: string }>()
</script>
<template>
  <section class="details">
    <h3>Основание ответа</h3>
    <ol v-if="data.steps.length" class="explanation-steps">
      <li v-for="s in data.steps" :key="s">{{ s }}</li>
    </ol>
    <p v-if="data.sources.length">Источники · {{ data.sources.join(', ') }}</p>
    <p v-for="a in data.assumptions" :key="a">Допущение · {{ a }}</p>
    <small>Trace ID · {{ trace }}</small>
  </section>
</template>

<style scoped>
.explanation-steps {
  list-style: decimal;
  padding-inline-start: 1.5rem;
  margin-block: 0.75rem;
}
.explanation-steps li {
  padding-inline-start: 0.25rem;
}
.explanation-steps li + li {
  margin-block-start: 0.375rem;
}
.explanation-steps li::marker {
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}
</style>
