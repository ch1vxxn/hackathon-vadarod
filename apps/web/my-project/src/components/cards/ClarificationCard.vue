<script setup lang="ts">
defineProps<{ text: string }>()
</script>
<template>
  <p class="question">{{ text }}</p>
</template>
