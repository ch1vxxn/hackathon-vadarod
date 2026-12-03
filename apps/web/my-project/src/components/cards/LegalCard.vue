<script setup lang="ts">
import type { Message } from '../../api/types'
import ForecastCard from './ForecastCard.vue'
defineProps<{ data: Message<'legal_answer'>['data']; answer: string }>()
const normalized = (text: string) => text.replace(/\s+/g, ' ').trim()
</script>
<template>
  <section v-if="data.claims.length || data.forecast" class="details legal-sources">
    <h3 v-if="data.claims.length">Источники</h3>
    <article v-for="claim in data.claims" :key="claim.text">
      <p v-if="!normalized(answer).includes(normalized(claim.text))">{{ claim.text }}</p>
      <details
        v-for="s in data.citations.filter((c) => claim.sourceIds.includes(c.id))"
        :key="s.id"
      >
        <summary>{{ s.locator }} · {{ s.title }}</summary>
        <p>Применимо на {{ s.asOf }}</p>
        <blockquote>{{ s.excerpt }}</blockquote>
        <a
          v-if="/^https?:\/\//i.test(s.url)"
          :href="s.url"
          target="_blank"
          rel="noopener noreferrer"
          >Открыть источник ↗</a
        >
      </details>
    </article>
    <ForecastCard v-if="data.forecast" :data="data.forecast" />
  </section>
</template>
<style scoped>
.legal-sources h3 {
  margin: 0 0 0.4rem;
}
.legal-sources summary {
  cursor: pointer;
  overflow-wrap: anywhere;
}
</style>
