<script setup lang="ts">
import { onMounted } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import {
  MessageCircle,
  ChartNoAxesColumnIncreasing,
  Files,
  Settings2,
  Plus,
  PanelLeft,
  Layers2,
  FlaskConical,
} from 'lucide-vue-next'
import { useChat } from './stores/chat'
import { demo } from './api/client'
import HistoryPanel from './components/HistoryPanel.vue'
const links = [
  { to: '/', name: 'Чат', icon: MessageCircle },
  { to: '/analytics', name: 'Аналитика', icon: ChartNoAxesColumnIncreasing },
  { to: '/documents', name: 'Документы', icon: Files },
  { to: '/settings', name: 'Настройки', icon: Settings2 },
]
const router = useRouter(),
  route = useRoute(),
  chat = useChat()
document.documentElement.dataset.theme = localStorage.getItem('bubi-theme') || 'light'
onMounted(() => {
  if (chat.current) chat.open(chat.current)
})
function fresh() {
  chat.fresh()
  router.push('/')
}
</script>
<template>
  <div class="shell">
    <aside>
      <div class="brand">
        <span class="brandmark"><Layers2 /></span>
        <div>СберБизнес<small>Рабочее пространство</small></div>
      </div>
      <nav aria-label="Основная навигация">
        <RouterLink v-for="l in links" :key="l.to" :to="l.to" :aria-label="l.name" :title="l.name"
          ><component :is="l.icon" /><span>{{ l.name }}</span></RouterLink
        >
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
          ><HistoryPanel /><button class="new-chat" :disabled="chat.busy" @click="fresh">
            <Plus :size="16" /><span>Новый диалог</span>
          </button>
        </div>
      </header>
      <RouterView />
    </section>
  </div>
</template>
