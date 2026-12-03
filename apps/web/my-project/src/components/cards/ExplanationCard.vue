<script setup lang="ts">
import { computed } from 'vue'
import type { Message } from '../../api/types'
import ReplyText from '../ReplyText.vue'

const props = defineProps<{ data: Message<'explanation'>['data']; trace: string; visibleUntil?: number }>()
const steps = computed(() => {
  let offset = 0
  return props.data.steps.map((text) => {
    const step = { text, offset }
    offset += text.length + 1
    return step
  })
})
</script>
<template>
  <section class="details">
    <h3>Основание ответа</h3>
    <ol v-if="data.steps.length" class="explanation-steps">
      <li v-for="step in steps" :key="step.offset">
        <ReplyText
          :text="step.text"
          :visible-until="visibleUntil === undefined ? undefined : Math.max(0, visibleUntil - step.offset)"
        />
      </li>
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
