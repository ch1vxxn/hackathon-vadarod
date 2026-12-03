<script setup lang="ts">
defineProps<{ text: string; visibleUntil?: number }>()
</script>

<template>
  <template v-if="visibleUntil !== undefined && visibleUntil < text.length">{{ text.slice(0, visibleUntil) }}<span class="typing-tail">{{ text.slice(visibleUntil) }}</span></template>
  <template v-else>{{ text }}</template>
</template>

<style scoped>
/* Reserve space for the complete answer so the cards and buttons stay in place. */
.typing-tail {
  color: transparent;
}
</style>
