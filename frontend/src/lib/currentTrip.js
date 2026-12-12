import { computed, ref } from 'vue'

// Solo se guarda el identificador. El servidor valida el dueño y el estado.
const key = 'bicisegura.currentTrip'
const id = ref(sessionStorage.getItem(key))
export const tripPath = computed(() => id.value ? '/recorrido/' + id.value : '')

// Entrega de un solo uso entre la selección y el recorrido recién creado.
let started
export function startTrip(trip, choice) {
  rememberTrip(trip)
  started = { trip, feature: { geometry: choice.geometry, properties: choice.p },
    at: Date.now(), token: localStorage.getItem('token') }
}

export function takeStartedTrip(tripId) {
  const snapshot = started
  started = undefined
  if (snapshot && String(snapshot.trip.id) === String(tripId) &&
      snapshot.token === localStorage.getItem('token') && Date.now() - snapshot.at < 15000) {
    return snapshot
  }
}

export function clearTrip(tripId = id.value) {
  if (String(tripId) !== id.value) return
  started = undefined
  id.value = null
  sessionStorage.removeItem(key)
}

export function rememberTrip(trip) {
  if (trip.status !== 'active' && trip.status !== 'paused') return clearTrip(trip.id)
  id.value = String(trip.id)
  sessionStorage.setItem(key, id.value)
}
