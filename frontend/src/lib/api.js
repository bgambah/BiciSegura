import axios from 'axios'
import router from '../router'
import { API } from './map'

export const api = axios.create({ baseURL: API })

// Adjunta el acceso actual incluso al reintentar una solicitud después de renovarlo.
api.interceptors.request.use((c) => {
  const t = localStorage.getItem('token')
  if (t) c.headers.Authorization = `Bearer ${t}`
  return c
})
let renewal
api.interceptors.response.use((response) => response, async (error) => {
  const request = error.config
  const access = localStorage.getItem('token')
  if (error.response?.status !== 401 || !access || !request || request.renewed) {
    throw error
  }
  const refresh = localStorage.getItem('refreshToken')
  if (!refresh) {
    await router.replace('/login')
    throw error
  }
  request.renewed = true
  if (request.headers?.Authorization !== 'Bearer ' + access) return api(request)
  try {
    if (renewal?.refresh !== refresh) {
      const attempt = { refresh }
      attempt.response = axios.post(API + '/auth/refresh/', { refresh })
        .finally(() => { if (renewal === attempt) renewal = null })
      renewal = attempt
    }
    const { data } = await renewal.response
    if (localStorage.getItem('refreshToken') !== refresh) throw error
    localStorage.setItem('token', data.access)
    return api(request)
  } catch {
    if (localStorage.getItem('refreshToken') === refresh) await router.replace('/login')
    throw error
  }
})

export function errMsg(error) {
  if (!error.response) return `No pudimos conectar con el servidor (${API}). Revisa que el backend esté corriendo.`
  const data = error.response.data
  if (typeof data?.detail === 'string') return data.detail
  if (data && typeof data === 'object') {
    const messages = Object.values(data).flat().filter((message) => typeof message === 'string')
    if (messages.length) return messages.join(' ')
  }
  return 'No se pudo completar la solicitud.'
}

export const KINDS = { safest: 'Más segura', fastest: 'Más rápida', bikeways: 'Más ciclorrutas' }
export const STATUS = { active: 'En marcha', paused: 'En pausa', finished: 'Finalizado' }

export const kmText = (m) => (m < 1000 ? `${m} m` : `${(m / 1000).toFixed(1)} km`)
export const minText = (s) => `${Math.max(1, Math.round(s / 60))} min`
// Segundos -> 00:00:00 (cronómetro del recorrido)
export const clockText = (s) =>
  [Math.floor(s / 3600), Math.floor((s % 3600) / 60), s % 60].map((n) => String(n).padStart(2, '0')).join(':')
// Color según el índice de seguridad (0 peligrosa, 100 segura)
export const tone = (i) => (i >= 70 ? 'ok' : i >= 40 ? 'warn' : 'bad')


const routeId = (feature) => String(feature.id ?? feature.properties?.id)
let lastSearch

export async function searchRoutes(query) {
  const token = localStorage.getItem('token')
  const { data } = await api.post('/routes/search/', query)
  const features = data.features || data
  const ids = features.map(routeId).join(',')
  lastSearch = { token, ids, features }
  return ids
}

export async function loadRouteChoices(ids) {
  if (lastSearch?.ids === ids && lastSearch.token === localStorage.getItem('token')) {
    return lastSearch.features
  }
  return Promise.all(ids.split(',').filter(Boolean).map(async (id) => {
    const { data } = await api.get('/routes/' + id + '/')
    return { ...data, id }
  }))
}
