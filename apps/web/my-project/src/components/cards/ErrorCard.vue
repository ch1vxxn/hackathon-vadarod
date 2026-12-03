<script setup lang="ts">
import ReplyText from '../ReplyText.vue'

defineProps<{ text: string; visibleUntil?: number }>()
</script>
<template>
  <p class="notice" role="alert"><ReplyText :text="text" :visible-until="visibleUntil" /></p>
</template>
