<script setup lang="ts">
import { ref } from 'vue'
import {
  DialogRoot,
  DialogTrigger,
  DialogPortal,
  DialogOverlay,
  DialogContent,
  DialogTitle,
  DialogDescription,
  DialogClose,
} from 'reka-ui'
import { History, X, MessageCircle } from 'lucide-vue-next'
import { useChat } from '../stores/chat'
import { useRouter } from 'vue-router'
const show = ref(false),
  chat = useChat(),
  router = useRouter()
async function open(id: string) {
  show.value = false
  await router.push('/')
  await chat.open(id)
}
</script>
<template>
  <DialogRoot v-model:open="show"
    ><DialogTrigger class="icon-btn" aria-label="История диалогов" title="История диалогов"
      ><History /></DialogTrigger
    ><DialogPortal
      ><DialogOverlay class="overlay" /><DialogContent class="history-modal"
        ><DialogTitle>История диалогов</DialogTitle
        ><DialogDescription>Выберите диалог для продолжения.</DialogDescription
        ><DialogClose class="close" aria-label="Закрыть"><X /></DialogClose>
        <p v-if="!chat.history.length">Пока нет диалогов.</p>
        <button v-for="h in chat.history" :key="h.id" :disabled="chat.busy" @click="open(h.id)">
          <MessageCircle :size="17" />{{ h.title }}
        </button></DialogContent
      ></DialogPortal
    ></DialogRoot
  >
</template>
