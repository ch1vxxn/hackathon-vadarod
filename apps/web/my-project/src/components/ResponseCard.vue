<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { Check, Copy, Pencil, ThumbsDown, ThumbsUp } from 'lucide-vue-next'
import type { Message, Draft, SmsProof } from '../api/types'
import { scope } from '../api/client'
import ReplyText from './ReplyText.vue'
import PaymentSms from './cards/PaymentSms.vue'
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
  visibleUntil?: number
  explanationVisibleUntil?: number
  active?: Draft | null
  busy: boolean
  canChoose?: boolean
  sentAt?: string
  explanation?: Message<'explanation'> | null
}>()
const emit = defineEmits<{
  decision: [Draft, 'confirm' | 'cancel', SmsProof?]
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
const clock = new Intl.DateTimeFormat('ru-RU', {
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
})
const messageTime = computed(() => {
  const date = new Date(props.sentAt ?? '')
  return Number.isNaN(date.getTime()) ? null : clock.format(date)
})
const active = computed(() =>
  props.m.kind === 'draft' &&
  props.active?.draftId === props.m.data.draftId &&
  props.active.version === props.m.data.version
    ? props.active
    : null,
)
</script>
<template>
  <article class="response" :class="{ mine: m.role === 'user' }">
    <small v-if="m.role !== 'user'" class="byline"><i></i>BUBI</small>
    <ClarificationCard
      v-if="m.kind === 'clarification'"
      :text="m.text"
      :visible-until="visibleUntil"
      :data="m.data"
      :can-choose="canChoose && !busy"
      @choose="emit('edit', $event)"
    /><ErrorCard v-else-if="m.kind === 'error'" :text="m.text" :visible-until="visibleUntil" />
    <p
      v-else-if="m.kind !== 'explanation' || !m.data.steps.length"
      class="message-text"
      :class="{ 'message-bubble': m.role === 'user' }"
    >
      <ReplyText :text="m.text" :visible-until="m.text === props.m.text ? visibleUntil : undefined" />
    </p>
    <DraftCard v-if="m.kind === 'draft'" :data="active ?? m.data" /><ForecastCard
      v-if="m.kind === 'forecast'"
      :data="m.data"
    />
    <LegalCard v-if="m.kind === 'legal_answer'" :data="m.data" :answer="m.text" /><StatusCard
      v-if="m.kind === 'payment_status'"
      :data="m.data"
    />
    <ExplanationCard v-if="m.kind === 'explanation'" :data="m.data" :trace="m.traceId" :visible-until="visibleUntil" /><SearchCard
      v-if="m.kind === 'search_result'"
      :data="m.data"
    />
    <div
      v-if="
        (active && (m.actions.includes('confirm') || m.actions.includes('cancel'))) ||
        m.actions.includes('retry')
      "
      class="actions"
    >
      <template v-if="active"
        ><PaymentSms
          v-if="m.actions.includes('confirm')"
          :key="active.draftId + ':' + active.version"
          :draft="active"
          :busy="busy"
          @confirm="emit('decision', active, 'confirm', $event)"
        /><button
          v-if="m.actions.includes('cancel')"
          :disabled="busy"
          @click="emit('decision', active, 'cancel')"
        >
          Отменить
        </button></template
      ><button v-if="m.actions.includes('retry')" :disabled="busy" @click="emit('retry')">
        Повторить запрос
      </button>
    </div>
    <footer class="message-meta">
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
        <button
          v-if="m.actions.includes('explain')"
          type="button"
          class="explain-action"
          :disabled="busy"
          :aria-expanded="Boolean(explanation)"
          @click="emit('explain', m.traceId)"
        >
          Почему?
        </button>
      </template>
      <time v-if="messageTime" :datetime="sentAt">{{ messageTime }}</time>
      <span v-else class="message-time" title="Время недоступно" aria-label="Время недоступно"
        >—</span
      >
      <span v-if="clipboard" :class="{ 'sr-only': clipboard === 'copied' }" role="status">{{
        clipboard === 'copied' ? 'Скопировано' : 'Не удалось скопировать'
      }}</span>
    </footer>
    <Transition name="explanation-reveal">
      <div v-if="explanation" class="explanation-reveal">
        <div class="explanation-content">
          <div class="message-explanation">
            <p v-if="!explanation.data.steps.length">
              <ReplyText :text="explanation.text" :visible-until="explanationVisibleUntil" />
            </p>
            <ExplanationCard
              :data="explanation.data"
              :trace="explanation.traceId"
              :visible-until="explanationVisibleUntil"
            />
          </div>
        </div>
      </div>
    </Transition>
  </article>
</template>

<style scoped>
.message-text:not(.message-bubble) {
  white-space: pre-wrap;
}
.message-bubble {
  padding: 11px 18px;
  background: var(--mint);
  border: 1px solid var(--line);
  border-radius: 18px 18px 6px 18px;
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
.message-meta time,
.message-time {
  margin-inline-start: 6px;
  font-variant-numeric: tabular-nums;
}
.message-meta button {
  display: inline-grid;
  place-items: center;
  min-width: 34px;
  min-height: 34px;
  border-radius: 8px;
}
.message-meta .explain-action {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  padding-inline: 8px;
}
.message-meta button[aria-expanded='true'] {
  background: var(--mint);
}
.message-explanation {
  border-inline-start: 2px solid var(--line);
  padding-inline-start: 12px;
  margin-top: 8px;
}
.explanation-reveal {
  display: grid;
  grid-template-rows: 1fr;
}
.explanation-content {
  min-height: 0;
  overflow: clip;
}
@media (prefers-reduced-motion: no-preference) {
  .explanation-reveal-enter-active,
  .explanation-reveal-leave-active {
    transition: grid-template-rows 230ms ease, opacity 180ms ease;
  }
  .explanation-reveal-enter-from,
  .explanation-reveal-leave-to {
    grid-template-rows: 0fr;
    opacity: 0;
  }
}
@media (pointer: coarse) {
  .message-meta button {
    min-width: 44px;
    min-height: 44px;
  }
}
.message-meta button:hover,
.message-meta button[aria-pressed='true'] {
  background: var(--mint);
  color: var(--green);
}
</style>
