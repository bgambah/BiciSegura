import axios from 'axios'
import router from '../router'
import { API } from './map'

export const api = axios.create({ baseURL: API })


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
  if (error.code === 'ECONNABORTED') return 'La consulta tardó demasiado. Inténtalo de nuevo.'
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

export const clockText = (s) =>
  [Math.floor(s / 3600), Math.floor((s % 3600) / 60), s % 60].map((n) => String(n).padStart(2, '0')).join(':')

export const tone = (i) => (i >= 70 ? 'ok' : i >= 40 ? 'warn' : 'bad')


const addresses = new Map()
let addressSession
// Equipara variantes de la nomenclatura de Bogotá sin cambiar el texto enviado al servidor.
function addressKey(text) {
  return text.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '')
    .replace(/[\s#.,–—-]+/g, ' ').trim()
    .replace(/^(?:cll?|calle) *(?=\d)/, 'calle ')
    .replace(/^(?:kr|cr|cra|carr|carrera) *(?=\d)/, 'carrera ')
}

function checkAddressSession() {
  const session = localStorage.getItem('refreshToken') || localStorage.getItem('token')
  if (session !== addressSession) {
    addresses.clear()
    addressSession = session
  }
}

export function matchingAddresses(query) {
  checkAddressSession()
  const prefix = addressKey(query)
  if (prefix.length < 3) return []
  const matches = new Map()
  const now = Date.now()
  for (const entry of addresses.values()) {
    if (entry.expires <= now) continue
    for (const item of entry.results) {
      if (addressKey(item.label).startsWith(prefix)) matches.set(item.label, item)
    }
  }
  return [...matches.values()].slice(0, 6)
}

export function cachedAddresses(query, results) {
  checkAddressSession()
  const key = addressKey(query)
  if (results !== undefined) {
    addresses.set(key, { results, expires: Date.now() + (results.length ? 180000 : 15000) })
    if (addresses.size > 40) addresses.delete(addresses.keys().next().value)
    return
  }
  const entry = addresses.get(key)
  if (entry && entry.expires > Date.now()) return entry.results
  addresses.delete(key)
}

let recentSearch
const routeId = (feature) => String(feature.id ?? feature.properties?.id)

export async function searchRoutes(query) {
  const { data } = await api.post('/routes/search/', query)
  const features = data.features || data
  const ids = features.map(routeId).join(',')
  recentSearch = { ids, features, token: localStorage.getItem('token'), at: Date.now() }
  return ids
}

export async function loadRouteChoices(ids) {
  const initial = recentSearch
  recentSearch = undefined
  if (initial?.ids === ids && initial.token === localStorage.getItem('token') && Date.now() - initial.at < 15000) {
    return initial.features
  }
  const { data } = await api.get('/routes/choices/', { params: { ids } })
  return data.features
}
