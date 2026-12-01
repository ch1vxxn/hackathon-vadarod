<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { Check, Copy, Pencil, ThumbsDown, ThumbsUp } from 'lucide-vue-next'
import type { Message, Draft } from '../api/types'
import { scope } from '../api/client'
import { useEntrance } from './useEntrance'
import DraftCard from './cards/DraftCard.vue'
import ForecastCard from './cards/ForecastCard.vue'
import LegalCard from './cards/LegalCard.vue'
import StatusCard from './cards/StatusCard.vue'
import ExplanationCard from './cards/ExplanationCard.vue'
import SearchCard from './cards/SearchCard.vue'
import ErrorCard from './cards/ErrorCard.vue'
import ClarificationCard from './cards/ClarificationCard.vue'
const props = defineProps<{
  m: Message
  active?: Draft | null
  busy: boolean
  canChoose?: boolean
  sentAt?: string
  explanation?: Message<'explanation'> | null
}>()
const emit = defineEmits<{
  decision: [Draft, 'confirm' | 'cancel']
  explain: [string]
  retry: []
  edit: [string]
}>()
const m = computed(() => {
  const message = props.m
  if (message.kind !== 'legal_answer') return message
  const ids = new Set(message.data.citations.map((source) => source.id))
  const claims = message.data.claims.filter(
    (claim) => claim.sourceIds.length > 0 && claim.sourceIds.every((id) => ids.has(id)),
  )
  if (
    claims.length === message.data.claims.length &&
    (claims.length > 0 || message.data.status !== 'supported')
  )
    return message
  return {
    ...message,
    text: 'Для части выводов недостаточно подтверждённых источников.',
    data: { ...message.data, claims },
  }
})
const ratingKey = computed(() => scope + 'rating:' + props.m.messageId)
type Rating = 'up' | 'down'
const savedRating = localStorage.getItem(ratingKey.value)
const rating = ref<Rating | null>(
  savedRating === 'up' || savedRating === 'down' ? savedRating : null,
)
function rate(value: Rating) {
  rating.value = rating.value === value ? null : value
  if (rating.value) localStorage.setItem(ratingKey.value, rating.value)
  else localStorage.removeItem(ratingKey.value)
}
const clipboard = ref<'copied' | 'failed'>()
let clipboardTimer: ReturnType<typeof setTimeout> | undefined
async function copyMessage() {
  clearTimeout(clipboardTimer)
  try {
    await navigator.clipboard.writeText(m.value.text)
    clipboard.value = 'copied'
  } catch {
    clipboard.value = 'failed'
  }
  clipboardTimer = setTimeout(() => (clipboard.value = undefined), 2200)
}
onBeforeUnmount(() => clearTimeout(clipboardTimer))
const clock = new Intl.DateTimeFormat('ru-RU', { hour: '2-digit', minute: '2-digit' })
const root = ref<HTMLElement>()
useEntrance(root)
const active = computed(() =>
  props.m.kind === 'draft' &&
  props.active?.draftId === props.m.data.draftId &&
  props.active.version === props.m.data.version
    ? props.active
    : null,
)
</script>
<template>
  <article ref="root" class="response" :class="{ mine: m.role === 'user' }">
    <small v-if="m.role !== 'user'" class="byline"><i></i>BUBI</small>
    <ClarificationCard
      v-if="m.kind === 'clarification'"
      :text="m.text"
      :data="m.data"
      :can-choose="canChoose && !busy"
      @choose="emit('edit', $event)"
    /><ErrorCard v-else-if="m.kind === 'error'" :text="m.text" />
    <p v-else :class="{ 'message-bubble': m.role === 'user' }">{{ m.text }}</p>
    <DraftCard v-if="m.kind === 'draft'" :data="active ?? m.data" /><ForecastCard
      v-if="m.kind === 'forecast'"
      :data="m.data"
    />
    <LegalCard v-if="m.kind === 'legal_answer'" :data="m.data" /><StatusCard
      v-if="m.kind === 'payment_status'"
      :data="m.data"
    />
    <ExplanationCard v-if="m.kind === 'explanation'" :data="m.data" :trace="m.traceId" /><SearchCard
      v-if="m.kind === 'search_result'"
      :data="m.data"
    />
    <div v-if="m.actions.length" class="actions">
      <template v-if="active"
        ><button
          v-if="m.actions.includes('confirm')"
          class="primary"
          :disabled="busy"
          @click="emit('decision', active, 'confirm')"
        >
          Подтвердить</button
        ><button
          v-if="m.actions.includes('cancel')"
          :disabled="busy"
          @click="emit('decision', active, 'cancel')"
        >
          Отменить
        </button></template
      ><button
        v-if="m.actions.includes('explain')"
        :disabled="busy"
        :aria-expanded="Boolean(explanation)"
        @click="emit('explain', m.traceId)"
      >
        Почему?</button
      ><button v-if="m.actions.includes('retry')" :disabled="busy" @click="emit('retry')">
        Повторить запрос
      </button>
    </div>
    <template v-if="explanation">
      <p>{{ explanation.text }}</p>
      <ExplanationCard :data="explanation.data" :trace="explanation.traceId" />
    </template>
    <footer class="message-meta">
      <time v-if="m.role === 'user' && sentAt" :datetime="sentAt">{{
        clock.format(new Date(sentAt))
      }}</time>
      <button
        type="button"
        aria-label="Копировать сообщение"
        title="Копировать"
        @click="copyMessage"
      >
        <Check v-if="clipboard === 'copied'" :size="15" /><Copy v-else :size="15" />
      </button>
      <button
        v-if="m.role === 'user'"
        type="button"
        aria-label="Редактировать сообщение"
        title="Редактировать"
        :disabled="busy"
        @click="emit('edit', m.text)"
      >
        <Pencil :size="15" />
      </button>
      <template v-else>
        <button
          type="button"
          aria-label="Поставить лайк"
          title="Лайк"
          :aria-pressed="rating === 'up'"
          @click="rate('up')"
        >
          <ThumbsUp :size="15" />
        </button>
        <button
          type="button"
          aria-label="Поставить дизлайк"
          title="Дизлайк"
          :aria-pressed="rating === 'down'"
          @click="rate('down')"
        >
          <ThumbsDown :size="15" />
        </button>
      </template>
      <span v-if="clipboard" :class="{ 'sr-only': clipboard === 'copied' }" role="status">{{
        clipboard === 'copied' ? 'Скопировано' : 'Не удалось скопировать'
      }}</span>
    </footer>
  </article>
</template>

<style scoped>
.message-bubble {
  padding: 11px 18px;
  background: var(--mint);
  border-radius: 18px 18px 4px 18px;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}
.message-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 3px;
  margin-top: 6px;
  color: var(--muted);
  font-size: 12px;
}
.mine .message-meta {
  justify-content: flex-end;
}
.message-meta time {
  margin-inline-end: 5px;
  font-variant-numeric: tabular-nums;
}
.message-meta button {
  display: inline-grid;
  place-items: center;
  width: 30px;
  height: 30px;
  border-radius: 8px;
}
.message-meta button:hover,
.message-meta button[aria-pressed='true'] {
  background: var(--mint);
  color: var(--green);
}
</style>
