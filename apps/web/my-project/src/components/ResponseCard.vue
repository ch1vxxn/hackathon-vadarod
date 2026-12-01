<script setup lang="ts">
import { computed, ref } from 'vue'
import type { Message, Draft } from '../api/types'
import { useEntrance } from './useEntrance'
import DraftCard from './cards/DraftCard.vue'
import ForecastCard from './cards/ForecastCard.vue'
import LegalCard from './cards/LegalCard.vue'
import StatusCard from './cards/StatusCard.vue'
import ExplanationCard from './cards/ExplanationCard.vue'
import SearchCard from './cards/SearchCard.vue'
import ErrorCard from './cards/ErrorCard.vue'
import ClarificationCard from './cards/ClarificationCard.vue'
const props = defineProps<{ m: Message; active?: Draft | null; busy: boolean }>()
const emit = defineEmits<{
  decision: [Draft, 'confirm' | 'cancel']
  explain: [string]
  retry: []
}>()
const root = ref<HTMLElement>()
useEntrance(root)
const active = computed(() =>
  props.m.kind === 'draft' && props.active?.draftId === props.m.data.draftId ? props.active : null,
)
</script>
<template>
  <article ref="root" class="response" :class="{ mine: m.role === 'user' }">
    <small v-if="m.role !== 'user'" class="byline"><i></i>BUBI</small>
    <ClarificationCard v-if="m.kind === 'clarification'" :text="m.text" /><ErrorCard
      v-else-if="m.kind === 'error'"
      :text="m.text"
    />
    <p v-else>{{ m.text }}</p>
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
    <div class="actions">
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
        @click="emit('explain', m.traceId)"
      >
        Почему?</button
      ><button v-if="m.actions.includes('retry')" :disabled="busy" @click="emit('retry')">
        Повторить запрос
      </button>
    </div>
  </article>
</template>
