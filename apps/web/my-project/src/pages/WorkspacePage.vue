<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ChartNoAxesCombined, Files, Search, ArrowRight } from 'lucide-vue-next'
import { useChat } from '../stores/chat'
import ForecastCard from '../components/cards/ForecastCard.vue'
import DraftCard from '../components/cards/DraftCard.vue'
import SearchCard from '../components/cards/SearchCard.vue'
import StatusCard from '../components/cards/StatusCard.vue'
import { scope, demo, baseURL } from '../api/client'
const chat = useChat(),
  route = useRoute(),
  router = useRouter(),
  query = ref('')
const forecast = computed(() => chat.messages.findLast((m) => m.kind === 'forecast'))
const docs = computed(() =>
  chat.messages.filter(
    (m) =>
      ['search_result', 'draft', 'payment_status'].includes(m.kind) &&
      JSON.stringify(m).toLowerCase().includes(query.value.toLowerCase()),
  ),
)
const token = ref(''),
  saved = ref(false)
const theme = ref(document.documentElement.dataset.theme ?? 'light')
function saveToken() {
  sessionStorage.setItem(scope + 'token', token.value)
  token.value = ''
  saved.value = true
}
const sharedId = ref('')
async function openShared() {
  await chat.open(sharedId.value.trim())
  if (!chat.error) await router.push('/')
}
function updateTheme() {
  document.documentElement.dataset.theme = theme.value
  localStorage.setItem('bubi-theme', theme.value)
}
function ask(text: string) {
  chat.input = text
  router.push('/')
}
</script>
<template>
  <main class="workspace">
    <template v-if="route.name === 'analytics'"
      ><h1>Аналитика</h1>
      <ForecastCard v-if="forecast?.kind === 'forecast'" :data="forecast.data" />
      <section v-else class="empty-panel">
        <ChartNoAxesCombined />
        <h2>Финансовый прогноз</h2>
        <p>Запросите прогноз в чате, чтобы увидеть баланс, обязательства и ожидаемый остаток.</p>
        <button class="primary" @click="ask('Хватит ли денег на оплату и аренду?')">
          Запросить прогноз <ArrowRight :size="16" />
        </button></section
    ></template>
    <template v-else-if="route.name === 'documents'"
      ><h1>Документы</h1>
      <label class="search"
        ><Search :size="18" /><input
          v-model="query"
          placeholder="Поиск по документам диалога"
          aria-label="Поиск документов" /></label
      ><template v-for="m in docs" :key="m.messageId"
        ><DraftCard v-if="m.kind === 'draft'" :data="m.data" /><SearchCard
          v-if="m.kind === 'search_result'"
          :data="m.data" /><StatusCard v-if="m.kind === 'payment_status'" :data="m.data"
      /></template>
      <section v-if="!docs.length" class="empty-panel">
        <Files />
        <h2>{{ query ? 'Совпадений нет' : 'Документы диалога' }}</h2>
        <p>
          {{
            query
              ? 'Измените поисковый запрос.'
              : 'Здесь появятся найденные платежи, черновики и их статусы.'
          }}
        </p>
        <button v-if="!query" @click="ask('Найди последнюю оплату Альфе')">Найти платёж</button>
      </section></template
    >
    <template v-else
      ><h1>Настройки</h1>
      <section class="details settings">
        <h2>Оформление</h2>
        <label
          >Тема интерфейса
          <select v-model="theme" @change="updateTheme">
            <option value="light">Светлая</option>
            <option value="dark">Тёмная</option>
          </select></label
        >
      </section>
      <section class="details settings">
        <h2>Подключение</h2>
        <p>{{ demo ? 'Демонстрационные данные · локальная сессия' : baseURL }}</p>
        <form v-if="!demo" @submit.prevent="saveToken">
          <label>Тестовый токен <input v-model="token" type="password" autocomplete="off" /></label
          ><button>Сохранить</button
          ><span v-if="saved" role="status">Сохранено для этой вкладки</span>
        </form>
        <form v-if="!demo" @submit.prevent="openShared">
          <label
            >ID общего диалога
            <input v-model="sharedId" :placeholder="chat.current || 'conversationId'" required
          /></label>
          <button :disabled="chat.busy">Открыть диалог</button>
          <p v-if="chat.error" role="alert">{{ chat.error }}</p>
        </form>
      </section></template
    >
  </main>
</template>
