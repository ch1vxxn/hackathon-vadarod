<script setup lang="ts">
import type { Message } from '../../api/types'
import ForecastCard from './ForecastCard.vue'
defineProps<{ data: Message<'legal_answer'>['data'] }>()
</script>
<template>
  <section class="details">
    <span class="tag">Правовая справка · {{ data.asOf }}</span>
    <article v-for="claim in data.claims" :key="claim.text">
      <p>{{ claim.text }}</p>
      <details
        v-for="s in data.citations.filter((c) => claim.sourceIds.includes(c.id))"
        :key="s.id"
      >
        <summary>{{ s.title }}</summary>
        <p>{{ s.locator }} · {{ s.asOf }}</p>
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
    <p v-if="data.status === 'needs_context'">Уточните обстоятельства в чате.</p>
    <p v-if="data.status === 'insufficient_sources'">Проверенных источников недостаточно.</p>
    <ForecastCard v-if="data.forecast" :data="data.forecast" />
  </section>
</template>
