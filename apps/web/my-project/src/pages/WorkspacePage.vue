<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  Files,
  Search,
  Store,
  Pencil,
  UserRound,
} from 'lucide-vue-next'
import { demo, readBankDocuments } from '../api/client'
import { useChat } from '../stores/chat'
import DraftCard from '../components/cards/DraftCard.vue'
import SearchCard from '../components/cards/SearchCard.vue'
import StatusCard from '../components/cards/StatusCard.vue'

const chat = useChat(),
  route = useRoute(),
  router = useRouter(),
  query = ref('')
const docs = computed(() =>
  chat.messages.filter(
    (m) =>
      ['search_result', 'draft', 'payment_status'].includes(m.kind) &&
      JSON.stringify(m).toLowerCase().includes(query.value.toLowerCase()),
  ),
)
const pageSize = 20
const bankDocuments = ref<Awaited<ReturnType<typeof readBankDocuments>>>([])
const loading = ref(false)
const loadError = ref('')
const offset = ref(0)
const hasMore = ref(false)
const visibleDocuments = computed(() => {
  const term = query.value.trim().toLowerCase()
  return bankDocuments.value.filter((document) =>
    [String(document.id), document.status.name, ...document.attributes.map((item) => item.value)]
      .some((value) => value?.toLowerCase().includes(term)),
  )
})

function field(document: (typeof bankDocuments.value)[number], name: string) {
  return document.attributes.find((item) => item.enumName === name)?.value
}

async function loadDocuments(append = false) {
  if (loading.value) return
  loading.value = true
  loadError.value = ''
  try {
    const start = append ? offset.value : 0
    const page = await readBankDocuments(start, pageSize)
    const existing = append ? bankDocuments.value : []
    const known = new Set(existing.map((document) => document.id))
    bankDocuments.value = [...existing, ...page.filter((document) => !known.has(document.id))]
    offset.value = start + page.length
    hasMore.value = page.length === pageSize
  } catch (error) {
    loadError.value = error instanceof Error ? error.message : 'Документы недоступны.'
  } finally {
    loading.value = false
  }
}

watch(() => route.name, (name) => {
  if (name === 'documents' && !demo) void loadDocuments()
}, { immediate: true })

const profileFields = [
  { key: 'name', label: 'Название', type: 'text' },
  { key: 'industry', label: 'Сфера деятельности', type: 'text' },
  { key: 'phone', label: 'Контактный телефон', type: 'tel' },
  { key: 'email', label: 'Email', type: 'email' },
] as const
const profile = ref({ name: '', industry: '', phone: '', email: '' })
try {
  const stored = JSON.parse(localStorage.getItem('bubi:web-profile') ?? '{}')
  for (const { key } of profileFields) {
    if (typeof stored?.[key] === 'string') profile.value[key] = stored[key]
  }
} catch {
  // A locally edited or obsolete value can be replaced by saving the profile.
}
const profileDraft = ref({ ...profile.value })
const editing = ref(false)
function editProfile() {
  profileDraft.value = { ...profile.value }
  editing.value = true
}
function cancelEdit() {
  profileDraft.value = { ...profile.value }
  editing.value = false
}
function saveProfile() {
  for (const { key } of profileFields) profile.value[key] = profileDraft.value[key].trim()
  profileDraft.value = { ...profile.value }
  localStorage.setItem('bubi:web-profile', JSON.stringify(profile.value))
  editing.value = false
}

function ask(text: string) {
  chat.input = text
  router.push('/')
}
</script>
<template>
  <main class="workspace">
    <template v-if="route.name === 'documents'"
      ><h1 data-page-reveal>Документы</h1>
      <label class="search" data-page-reveal
        ><Search :size="18" /><input
          v-model="query"
          placeholder="Поиск по документам"
          aria-label="Поиск документов" /></label>
      <template v-if="!demo">
        <p v-if="loading" role="status">Загружаем документы…</p>
        <section v-if="loadError" class="empty-panel" role="alert">
          <p>{{ loadError }}</p>
          <button type="button" @click="loadDocuments()">Повторить</button>
        </section>
        <article v-for="document in visibleDocuments" :key="document.id" class="details bank-document">
          <h2>{{ field(document, 'COMMON_COLUMNS_CONTRAGENT') || 'Документ № ' + document.id }}</h2>
          <p>{{ field(document, 'PAYMENT_PURPOSE') }}</p>
          <p>№ {{ document.id }} · {{ document.status.name }}<span v-if="field(document, 'COMMON_COLUMNS_DOC_DATE')">
            · {{ field(document, 'COMMON_COLUMNS_DOC_DATE') }}</span></p>
          <strong v-if="field(document, 'COMMON_COLUMNS_AMOUNT')">{{ field(document, 'COMMON_COLUMNS_AMOUNT') }}
            {{ field(document, 'COMMON_COLUMNS_CUSTOMER_CURRENCY_CODE') === '933' ? 'BYN' : field(document, 'COMMON_COLUMNS_CUSTOMER_CURRENCY_CODE') }}</strong>
        </article>
        <section v-if="!loading && !loadError && !visibleDocuments.length" class="empty-panel">
          <Files />
          <h2>{{ query ? 'Совпадений нет среди загруженных документов' : 'Документов пока нет' }}</h2>
        </section>
        <button v-if="hasMore" type="button" class="profile-edit" :disabled="loading" @click="loadDocuments(true)">Показать ещё</button>
      </template>
      <template v-else>
      <template v-for="m in docs" :key="m.messageId"
        ><DraftCard v-if="m.kind === 'draft'" :data="m.data" /><SearchCard
          v-if="m.kind === 'search_result'"
          :data="m.data" /><StatusCard v-if="m.kind === 'payment_status'" :data="m.data"
      /></template>
      <section v-if="!docs.length" class="empty-panel" data-page-reveal>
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
      </section>
      </template>
    </template>
    <template v-else>
      <h1 data-page-reveal>Настройки</h1>
      <div class="profile-tab"><UserRound :size="16" /> Профиль</div>
      <div class="profile-layout">
        <section class="details profile-card" data-page-reveal>
          <div class="profile-icon"><Store :size="32" /></div>
          <h2>{{ profile.name || 'Предприниматель' }}</h2>
          <p>Локальный профиль</p>
          <button v-if="!editing" type="button" class="profile-edit" @click="editProfile">
            <Pencil :size="15" /> Редактировать
          </button>
        </section>
        <form class="details profile-form" data-page-reveal @submit.prevent="saveProfile">
          <label v-for="field in profileFields" :key="field.key">
            {{ field.label }}
            <input
              :type="field.type"
              :readonly="!editing"
              :placeholder="editing ? '' : 'Не указано'"
              v-model="profileDraft[field.key]"
              :maxlength="180"
            />
          </label>
          <div v-if="editing" class="actions">
            <button class="primary">Сохранить</button>
            <button type="button" @click="cancelEdit">Отмена</button>
          </div>
        </form>
      </div>
    </template>
  </main>
</template>

<style scoped>
.bank-document {
  margin: 12px 0;
  display: grid;
  gap: 5px;
}
.bank-document p {
  overflow-wrap: anywhere;
}

.profile-tab {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  margin: 20px 0 10px;
  padding: 9px 15px;
  color: var(--green);
  background: var(--mint);
  border-radius: 12px;
  font-weight: 600;
}
.profile-layout {
  display: grid;
  grid-template-columns: minmax(195px, 0.8fr) minmax(0, 1.5fr);
  gap: 16px;
  align-items: start;
}
.profile-card {
  text-align: center;
  padding: 26px 16px;
}
.profile-icon {
  width: 66px;
  height: 66px;
  display: grid;
  place-items: center;
  margin: 0 auto 15px;
  color: var(--green);
  background: var(--mint);
  border-radius: 50%;
}
.profile-edit {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  border-radius: 9px;
  padding: 9px 12px;
  margin-top: 8px;
  background: var(--tint);
}
.profile-form {
  display: grid;
  gap: 13px;
}
.profile-form label {
  display: grid;
  gap: 5px;
  font-size: 13px;
  color: var(--muted);
}
.profile-form input {
  width: 100%;
  color: var(--ink);
  border: 1px solid var(--line);
  border-radius: 9px;
  padding: 8px 10px;
}
@media (max-width: 640px) {
  .profile-layout {
    grid-template-columns: 1fr;
    gap: 0;
  }
}
</style>
