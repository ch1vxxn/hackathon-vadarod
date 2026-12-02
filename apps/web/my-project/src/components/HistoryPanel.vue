<script setup lang="ts">
import { computed } from 'vue'
import { CollapsibleRoot, CollapsibleTrigger, CollapsibleContent } from 'reka-ui'
import { ChevronRight, History, ListChecks, MessageCircle } from 'lucide-vue-next'
import { useRouter } from 'vue-router'
import { useChat } from '../stores/chat'

const props = defineProps<{ operations?: boolean; expanded: boolean }>()
const emit = defineEmits<{ 'update:expanded': [boolean] }>()
const chat = useChat()
const router = useRouter()
const title = computed(() => (props.operations ? 'История операций' : 'История диалогов'))
const records = computed(() => chat.messages.filter((m) => m.kind === 'payment_status').reverse())

async function open(id: string) {
  await router.push('/')
  await chat.open(id)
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
      <div class="history-list">
        <template v-if="operations">
          <p v-if="!records.length">В этом диалоге пока нет решений по платежам.</p>
          <ul v-else>
            <li v-for="m in records" :key="m.messageId">
              {{ m.text }}
              <small v-if="m.data.documentId">Документ № {{ m.data.documentId }}</small>
            </li>
          </ul>
        </template>
        <template v-else>
          <p v-if="!chat.history.length">Пока нет диалогов.</p>
          <ul v-else>
            <li v-for="h in chat.history" :key="h.id">
              <button
                type="button"
                :disabled="!chat.canSwitch"
                :aria-current="h.id === chat.current ? 'true' : undefined"
                @click="open(h.id)"
              >
                <MessageCircle :size="15" aria-hidden="true" />
                <span>{{ h.title }}</span>
              </button>
            </li>
          </ul>
        </template>
      </div>
    </CollapsibleContent>
  </CollapsibleRoot>
</template>
