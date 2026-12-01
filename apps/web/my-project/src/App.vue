<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import {
  MessageCircle,
  ChartNoAxesColumnIncreasing,
  Files,
  Settings2,
  Plus,
  Sun,
  Moon,
  PanelLeft,
  FlaskConical,
} from 'lucide-vue-next'
import { useChat } from './stores/chat'
import { demo } from './api/client'
import HistoryPanel from './components/HistoryPanel.vue'
import BubiSplashScreen from './components/BubiSplashScreen.vue'
import { useThemeWave } from './components/useThemeWave'
import { usePageMotion } from './components/usePageMotion'
const links = [
  { to: '/', name: 'Чат', icon: MessageCircle },
  { to: '/analytics', name: 'Аналитика', icon: ChartNoAxesColumnIncreasing },
  { to: '/documents', name: 'Документы', icon: Files },
  { to: '/settings', name: 'Настройки', icon: Settings2 },
]
const router = useRouter(),
  route = useRoute(),
  chat = useChat()
const { dark, switching, toggleTheme } = useThemeWave()
const navigation = ref<HTMLElement>()
const activeIndicator = ref<HTMLElement>()
const { enterPage } = usePageMotion(navigation, activeIndicator, () => route.path)
const initialized = ref(false)
const starting = ref(true)
const expandedHistory = ref<'chats' | 'operations'>()
onMounted(async () => {
  try {
    await router.isReady()
    const shared = route.query.conversation
    if (typeof shared === 'string' && shared) await chat.open(shared)
    else if (chat.current) await chat.open(chat.current, true)
  } finally {
    initialized.value = true
  }
})
function fresh() {
  chat.fresh()
  router.push('/')
}
</script>
<template>
  <BubiSplashScreen v-if="starting" :ready="initialized" @complete="starting = false" />
  <div class="shell" :inert="starting" :aria-hidden="starting || undefined">
    <aside>
      <div class="brand">
        <span class="brandmark" aria-hidden="true">
          <svg viewBox="0 0 96 96" fill="none">
            <path d="M70 18A37 37 0 1 0 85 48" stroke="currentColor" stroke-width="10" />
            <path d="M30 38 46 48 77 25 83 33 46 60 30 50Z" fill="currentColor" />
          </svg>
        </span>
        <div>Сбер Бизнес<small>Рабочее пространство</small></div>
      </div>
      <nav ref="navigation" aria-label="Основная навигация">
        <span ref="activeIndicator" class="nav-indicator" aria-hidden="true"></span>
        <RouterLink v-for="l in links" :key="l.to" :to="l.to" :aria-label="l.name" :title="l.name"
          ><component :is="l.icon" /><span>{{ l.name }}</span></RouterLink
        >
        <HistoryPanel
          :expanded="expandedHistory === 'chats'"
          @update:expanded="expandedHistory = $event ? 'chats' : undefined"
        /><HistoryPanel
          operations
          :expanded="expandedHistory === 'operations'"
          @update:expanded="expandedHistory = $event ? 'operations' : undefined"
        />
      </nav>
      <div class="sidebar-bottom">
        <div class="session">
          <span class="avatar">ИП</span>
          <div>
            Предприниматель<small>{{ demo ? 'Демо-профиль' : 'Рабочий профиль' }}</small>
          </div>
        </div>
      </div>
    </aside>
    <section class="content">
      <header class="topbar">
        <div class="crumb">
          <PanelLeft :size="17" /><span>Рабочее пространство</span><b>/</b
          ><strong>{{ links.find((l) => l.to === route.path)?.name }}</strong>
        </div>
        <div class="top-actions">
          <span v-if="demo" class="demo"><FlaskConical :size="14" />Демо</span
          ><button
            class="icon-btn theme-toggle"
            :aria-label="dark ? 'Включить светлую тему' : 'Включить тёмную тему'"
            :title="dark ? 'Светлая тема' : 'Тёмная тема'"
            :aria-pressed="dark"
            :aria-disabled="switching || undefined"
            @click="toggleTheme"
          >
            <Sun v-if="dark" /><Moon v-else /></button
          ><button class="new-chat" :disabled="chat.busy" @click="fresh">
            <Plus :size="16" /><span>Новый диалог</span>
          </button>
        </div>
      </header>
      <RouterView v-slot="{ Component, route: pageRoute }">
        <Transition :css="false" @enter="enterPage">
          <div v-if="Component" :key="pageRoute.name" class="page-frame">
            <component :is="Component" />
          </div>
        </Transition>
      </RouterView>
    </section>
  </div>
  <div class="theme-wave-layer" aria-hidden="true"></div>
</template>
