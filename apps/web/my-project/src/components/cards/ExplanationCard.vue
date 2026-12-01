<script setup lang="ts">
import type { Message } from '../../api/types'
defineProps<{ data: Message<'explanation'>['data']; trace: string }>()
</script>
<template>
  <section class="details">
    <h3>Основание ответа</h3>
    <ol>
      <li v-for="s in data.steps" :key="s">{{ s }}</li>
    </ol>
    <p>Источники · {{ data.sources.join(', ') }}</p>
    <p v-for="a in data.assumptions" :key="a">Допущение · {{ a }}</p>
    <small>Trace ID · {{ trace }}</small>
  </section>
</template>
