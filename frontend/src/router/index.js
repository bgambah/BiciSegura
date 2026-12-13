import { clearTrip } from '../lib/currentTrip'
import { createRouter, createWebHistory } from 'vue-router'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/login', component: () => import('../views/LoginView.vue'), meta: { bare: true } },
    { path: '/privacidad', component: () => import('../views/PrivacidadView.vue'), meta: { bare: true } },
    { path: '/recuperar', component: () => import('../views/PasswordResetView.vue'), meta: { bare: true } },
    { path: '/restablecer', component: () => import('../views/PasswordResetView.vue'), meta: { bare: true } },
    { path: '/administracion', component: () => import('../views/AdminView.vue') },
    { path: '/', component: () => import('../views/RutasView.vue') },
    { path: '/elegir', component: () => import('../views/ElegirRutaView.vue') },
    { path: '/recorrido/:id', component: () => import('../views/RecorridoView.vue') },
    { path: '/incidentes', component: () => import('../views/IncidentesView.vue') },
    { path: '/reportar', component: () => import('../views/ReportarView.vue') },
    { path: '/perfil', component: () => import('../views/PerfilView.vue') }
  ]
})

router.beforeEach((to) => {
 
  if (to.path === '/login') { clearTrip(); localStorage.removeItem('token'); localStorage.removeItem('refreshToken'); localStorage.removeItem('guest'); return true }
  if (!to.meta.bare && !localStorage.getItem('token')) return '/login'
})

export default router
