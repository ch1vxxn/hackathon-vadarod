import { createRouter, createWebHistory } from 'vue-router'
import ChatPage from '../pages/ChatPage.vue'
const workspace = () => import('../pages/WorkspacePage.vue')
export default createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    { path: '/', name: 'chat', component: ChatPage },
    { path: '/analytics', name: 'analytics', component: workspace },
    { path: '/documents', name: 'documents', component: workspace },
    { path: '/settings', name: 'settings', component: workspace },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})
