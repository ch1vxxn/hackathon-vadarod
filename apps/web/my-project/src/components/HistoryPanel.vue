<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { CollapsibleRoot, CollapsibleTrigger, CollapsibleContent } from 'reka-ui'
import { ChevronRight, History, ListChecks, MessageCircle } from 'lucide-vue-next'
import { useRouter } from 'vue-router'
import { useChat } from '../stores/chat'
import { client } from '../api/client'
import { money, type Operation } from '../api/types'

const props = defineProps<{ operations?: boolean; expanded: boolean }>()
const emit = defineEmits<{ 'update:expanded': [boolean] }>()
const chat = useChat()
const router = useRouter()
const title = computed(() => (props.operations ? 'История операций' : 'История диалогов'))
const records = ref<Operation[]>([])
const loaded = ref(false)
const opening = ref<string>()
const historyList = ref<HTMLElement>()
let scrollTop = 0
watch(historyList, (element) => {
  if (element) element.scrollTop = scrollTop
}, { flush: 'post' })
const loading = ref(false)
const failed = ref(false)
const executionTime = new Intl.DateTimeFormat('ru-RU', {
  dateStyle: 'short',
  timeStyle: 'short',
  timeZone: 'Europe/Minsk',
})
let requestId = 0

async function loadOperations() {
  const id = ++requestId
  loading.value = true
  failed.value = false
  try {
    const recent = await (await client()).recentOperations()
    if (id === requestId) {
      records.value = recent
      loaded.value = true
    }
  } catch {
    if (id === requestId) failed.value = true
  } finally {
    if (id === requestId) loading.value = false
  }
}

if (props.operations) {
  watch([() => props.expanded, () => chat.busy], ([expanded, busy], [wasExpanded, wasBusy]) => {
    if (expanded && (!wasExpanded || (!busy && wasBusy))) void loadOperations()
  })
}

async function open(id: string) {
  if (opening.value) return
  opening.value = id
  try {
    if (id !== chat.current || !chat.conversation) await chat.open(id)
    await router.push('/')
  } finally {
    opening.value = undefined
  }
}
</script>

<template>
  <CollapsibleRoot
    :open="expanded"
    class="history-section"
    @update:open="emit('update:expanded', $event)"
  >
    <CollapsibleTrigger class="history-link" :aria-label="title" :title="title">
      <ListChecks v-if="operations" /><History v-else />
      <span>{{ title }}</span>
      <ChevronRight class="history-chevron" aria-hidden="true" />
    </CollapsibleTrigger>
    <CollapsibleContent class="history-content">
      <div
        ref="historyList"
        class="history-list"
        :aria-busy="(operations ? loading : !!opening) || undefined"
        @scroll.passive="scrollTop = ($event.currentTarget as HTMLElement).scrollTop"
      >
        <template v-if="operations">
          <p v-if="loading && !loaded" role="status">Загружаем операции…</p>
          <p v-else-if="loaded && !records.length">За последние 48 часов исполненных операций нет.</p>
          <ul v-if="records.length">
            <li v-for="operation in records" :key="`${operation.documentId}:${operation.executedAt}`">
              <strong>{{ operation.recipientName || operation.purpose || 'Банковская операция' }}</strong>
              <small>
                {{ money(operation.amount, operation.currency ?? '').trim() }} ·
                <time :datetime="operation.executedAt">{{ executionTime.format(new Date(operation.executedAt)) }}</time>
              </small>
              <small>Документ № {{ operation.documentId }}</small>
            </li>
          </ul>
          <div v-if="failed">
            <p role="alert">{{
              loaded ? 'Не удалось обновить историю операций.' : 'Не удалось загрузить историю операций.'
            }}</p>
            <button type="button" @click="loadOperations">Повторить</button>
          </div>
        </template>
        <template v-else>
          <p v-if="!chat.history.length">Пока нет диалогов.</p>
          <ul v-else>
            <li v-for="h in chat.history" :key="h.id">
              <button
                type="button"
                :disabled="!chat.canSwitch || !!opening"
                :aria-current="h.id === chat.current ? 'true' : undefined"
                @click="open(h.id)"
              >
                <MessageCircle :size="15" aria-hidden="true" />
                <span>{{ h.title }}</span>
                <span v-if="opening === h.id" class="sr-only" role="status">Открываем диалог…</span>
              </button>
            </li>
          </ul>
        </template>
      </div>
    </CollapsibleContent>
  </CollapsibleRoot>
</template>
