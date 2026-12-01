<script setup lang="ts">
defineProps<{ text: string }>()
</script>
<template>
  <p class="notice" role="alert">{{ text }}</p>
</template>
