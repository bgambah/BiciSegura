<template>
  <div class="page">
    <h1>{{ TITLE[trip?.status] || 'Tu recorrido' }}</h1>
    <p v-if="err" class="err">{{ err }}</p>
    <p v-if="navigationNotice" role="status">{{ navigationNotice }}</p>
    <p v-if="!trip && !err" role="status">Cargando recorrido…</p>
    <div v-show="trip" class="split">
      <div>
        <div v-if="trip" class="card">
          <div v-if="!editing" class="row namebar">
            <b class="tname">{{ trip.name || `Recorrido ${trip.id}` }}</b>
            <button type="button" class="btn ghost sm" @click="startEdit">Renombrar</button>
          </div>
          <div v-else>
            <input v-model="draft" maxlength="100" placeholder="Nombre del recorrido" aria-label="Nombre del recorrido"
                   @keyup.enter="saveName" @keyup.esc="editing = false" />
            <div class="row namebar">
              <button type="button" class="btn sm" :disabled="busy" @click="saveName">Guardar</button>
              <button type="button" class="btn ghost sm" @click="editing = false">Cancelar</button>
            </div>
            <p class="muted">Déjalo vacío para volver a "Recorrido {{ trip.id }}".</p>
          </div>

          <div class="clock" :class="{ off: trip.status !== 'active' }" role="timer" aria-live="off">{{ clock }}</div>
          <span class="muted">{{ CLOCK_LABEL[trip.status] }}</span>
        </div>

        <div v-if="info" class="card" style="margin-top:.6rem">
          <span class="tag" style="margin-left:0">{{ STATUS[trip.status] }}</span>
          <div class="stats">
            <span><b>{{ minText(info.duration_s) }}</b><span class="muted">tiempo estimado</span></span>
            <span><b>{{ kmText(info.distance_m) }}</b><span class="muted">distancia</span></span>
            <span><b :class="tone(info.safety_index)">{{ info.safety_index }}/100</b><span class="muted">seguridad</span></span>
          </div>
        </div>

        <template v-if="trip && trip.status !== 'finished'">
          <button v-if="trip.status === 'active'" class="btn ghost" :disabled="busy" @click="setStatus('paused')">Pausar</button>
          <button v-else class="btn" :disabled="busy" @click="setStatus('active')">Reanudar</button>
          <router-link to="/reportar" class="btn ghost">Reportar incidente</router-link>
          <button class="btn" :disabled="busy" @click="setStatus('finished')">Finalizar recorrido</button>
        </template>
        <template v-else-if="trip">
          <router-link to="/" class="btn">Buscar otra ruta</router-link>
          <router-link to="/perfil" class="btn ghost">Ver mi historial</router-link>
        </template>

        <h2>Peligros cerca</h2>
        <div v-if="trip && trip.status !== 'finished'" class="row">
          <button type="button" class="btn ghost sm" :aria-pressed="alertsEnabled" @click="toggleAlerts">
            {{ alertsEnabled ? 'Silenciar alertas' : 'Activar alertas sonoras' }}
          </button>
          <span v-if="alertError" class="muted" role="status">{{ alertError }}</span>
        </div>
        <p v-if="gps === false" class="muted">Perdimos la ubicación GPS. Las alertas se reanudarán al recuperar la señal.</p>
        <p v-if="trip?.status !== 'active' && trip" class="muted">Los peligros se actualizan mientras el recorrido está en marcha.</p>
        <p v-else-if="gps === null" class="muted">Buscando tu ubicación…</p>
        <p v-else-if="gps && !hazardsReady && !hazardNotice" class="muted">Consultando incidentes cercanos…</p>
        <p v-else-if="gps && !hazards.length && !hazardNotice" class="muted">No hay incidentes activos a menos de 300 m.</p>
        <p v-if="hazardNotice" role="status">{{ hazardNotice }}</p>
        <div v-for="h in hazards.slice(0, 5)" :key="h.id" class="card" style="margin-top:.6rem">
          <b>{{ h.label }}</b> <span class="muted">a {{ h.dist }} m</span>
          <div class="muted">Severidad {{ SEVERITY[h.severity]?.toLowerCase() }}</div>
        </div>
      </div>
      <div class="trip-map">
        <div ref="el" class="map"></div>
        <button v-if="trip?.status === 'active' && !following" class="recenter"
                type="button" :disabled="!gps" @click="recenter">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
            <circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3" fill="currentColor"/>
            <path d="M12 0v4m0 16v4M0 12h4m16 0h4"/>
          </svg>
          {{ gps ? 'Volver a centrar' : 'Buscando GPS…' }}
        </button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { rememberTrip, clearTrip, takeStartedTrip } from '../lib/currentTrip'
import { ref, computed, nextTick, onActivated, onMounted, onBeforeUnmount } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { createMap, dot, iconFor, L, TYPES, SEVERITY } from '../lib/map'
import { api, errMsg, STATUS, kmText, minText, tone, clockText } from '../lib/api'

const route = useRoute(), router = useRouter()
const el = ref(null), trip = ref(null), info = ref(null), hazards = ref([])
const err = ref(''), busy = ref(false)
const gps = ref(null)   // null: esperando, true: con GPS, false: sin GPS
const editing = ref(false), draft = ref('')
const TITLE = { active: 'Tu ruta está en marcha', paused: 'Recorrido en pausa', finished: 'Recorrido finalizado' }
const CLOCK_LABEL = { active: 'Tiempo de recorrido', paused: 'Cronómetro en pausa', finished: 'Tiempo total' }

// Cronómetro: el servidor manda los segundos acumulados (sin contar pausas) y aquí solo se
// avanza mientras el recorrido está en marcha. Así no depende del reloj del dispositivo.
const base = ref(0), now = ref(Date.now())
let t0 = Date.now(), tick
const clock = computed(() =>
  clockText(base.value + (trip.value?.status === 'active' ? Math.floor((now.value - t0) / 1000) : 0)))

function sync(data) {
  if (disposed) return
  rememberTrip(data)
  trip.value = data
  base.value = data.elapsed_s
  t0 = Date.now(); now.value = t0
}

function startEdit() { draft.value = trip.value.name; editing.value = true }

async function saveName() {
  busy.value = true; err.value = ''
  try {
    sync((await api.patch(`/trips/${trip.value.id}/`, { name: draft.value.trim() })).data)
    editing.value = false
  } catch (e) {
    err.value = errMsg(e)
  } finally {
    busy.value = false
  }
}

let map, watchId, pin, here = null, destination, arrivalRadius
const following = ref(true)
let initialZoom = true

function followPosition() {
  if (!following.value || !here || !el.value?.isConnected || trip.value?.status !== 'active') return
  map.setView(here, initialZoom ? 17 : map.getZoom(), { animate: false })
  initialZoom = false
}

function recenter() {
  if (!here) return
  following.value = true
  initialZoom = true
  followPosition()
}

function notifyArrival() {
  try { navigator.vibrate?.([250, 120, 400]) } catch { /* El aviso visual sigue disponible. */ }
  // El aviso sobrevive al cambio de vista y tampoco interrumpe un reporte en edición.
  const notice = document.createElement('div')
  notice.className = 'trip-arrival'
  notice.setAttribute('role', 'status')
  document.body.appendChild(notice)
  notice.textContent = '✓ ¡Llegaste a tu destino!'
  setTimeout(() => notice.remove(), 6000)
}
let hazardTimer, hazardPending = false
const hazardNotice = ref('')
const seenHazards = new Set()
const HAZARD_REFRESH_MS = 5000
const ARRIVAL_RADIUS_M = 40
let audio
let disposed = false, hazardRequest = 0
const navigationNotice = ref('')
let navigationLine, destinationPin, originPin, offRouteFixes = 0, nextRerouteAt = 0, rerouting = false
let routePoints = []
const alertsEnabled = ref(false), alertError = ref('')
const notified = new Set()

async function toggleAlerts() {
  alertError.value = ''
  if (alertsEnabled.value) { alertsEnabled.value = false; return }
  try {
    if (window.AudioContext) {
      audio ||= new AudioContext()
      await audio.resume()
    }
  } catch {
    alertError.value = 'El navegador bloqueó el audio.'
  }
  if (disposed) return
  alertsEnabled.value = audio?.state === 'running' || !!navigator.vibrate
  if (!alertsEnabled.value) alertError.value = 'Este dispositivo muestra las alertas en pantalla.'
  if (gps.value && trip.value?.status === 'active') notifyHazards()
}

function notifyHazards() {
  if (!alertsEnabled.value) return
  const nearby = hazards.value.filter((hazard) => !notified.has(hazard.id))
  if (!nearby.length) return
  nearby.forEach((hazard) => notified.add(hazard.id))
  navigator.vibrate?.([200, 100, 200])
  if (audio?.state !== 'running') return
  const oscillator = audio.createOscillator()
  const gain = audio.createGain()
  oscillator.frequency.value = 660
  gain.gain.setValueAtTime(0.12, audio.currentTime)
  gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + 0.35)
  oscillator.connect(gain).connect(audio.destination)
  oscillator.start()
  oscillator.stop(audio.currentTime + 0.35)
}


const hazardMarkers = new Map()
const hazardsReady = ref(false)

function updateMarkers(features) {
  const visible = new Set()
  for (const f of features) {
    const [lng, lat] = f.geometry.coordinates
    const type = f.properties.type
    const id = f.id ?? f.properties.id
    visible.add(id)
    const old = hazardMarkers.get(id)
    if (old && old.lat === lat && old.lng === lng && old.type === type) continue
    old?.marker.remove()
    const marker = L.marker([lat, lng], { icon: iconFor(type) }).addTo(map)
    hazardMarkers.set(id, { marker, lat, lng, type })
  }
  for (const [id, entry] of hazardMarkers) {
    if (!visible.has(id)) {
      entry.marker.remove()
      hazardMarkers.delete(id)
    }
  }
}

function resetHazards() {
  ++hazardRequest
  hazardPending = false
  hazardsReady.value = false
  hazards.value = []
  hazardNotice.value = ''
  seenHazards.clear()
  updateMarkers([])
}

async function loadHazards() {
  if (!here || hazardPending || trip.value?.status !== 'active') return
  hazardPending = true
  const request = ++hazardRequest
  const position = here
  try {
    const { data } = await api.get('/reports/nearby/', { params: { lat: here.lat, lng: here.lng, radius: 300, compact: 1 }, timeout: 4500 })
    if (disposed || request !== hazardRequest || trip.value?.status !== 'active') return
    const feats = data.features || []
    updateMarkers(feats)
    hazardsReady.value = true
    const me = L.latLng(position.lat, position.lng)
    hazards.value = feats.map((f) => {
      const [lng, lat] = f.geometry.coordinates
      return {
        id: f.id ?? f.properties.id,
        label: TYPES.find((t) => t.v === f.properties.type)?.l || f.properties.type,
        severity: f.properties.severity,
        dist: Math.round(me.distanceTo([lat, lng]))
      }
    }).sort((a, b) => a.dist - b.dist)
    if (gps.value) {
      const incoming = hazards.value.filter((hazard) => !seenHazards.has(hazard.id))
      if (incoming.length) {
        hazardNotice.value = incoming.map((hazard) => `${hazard.label} a ${hazard.dist} m`).join(' · ')
      } else hazardNotice.value = ''
      seenHazards.clear()
      hazards.value.forEach((hazard) => seenHazards.add(hazard.id))
      notifyHazards()
    }
  } catch {
    if (request === hazardRequest) hazardNotice.value = 'No se pudieron actualizar los incidentes cercanos.'
  } finally {
    if (request === hazardRequest) hazardPending = false
  }
}

function showRoute(feature) {
  const firstRoute = !navigationLine
  info.value = feature.properties
  const points = feature.geometry.coordinates.map(([lng, lat]) => L.latLng(lat, lng))
  routePoints = points.map((point) => L.CRS.EPSG3857.project(point))
  if (navigationLine) navigationLine.setLatLngs(points)
  else navigationLine = L.polyline(points, { color: '#8b5cf6', weight: 6 }).addTo(map)
  originPin?.remove()
  destinationPin?.remove()
  originPin = dot(map, points[0], '#34d399')
  destination = points.at(-1)
  arrivalRadius = Math.min(ARRIVAL_RADIUS_M, points[0].distanceTo(destination) / 2)
  destinationPin = dot(map, destination, '#a78bfa')
  if (firstRoute) map.fitBounds(navigationLine.getBounds(), { padding: [30, 30], animate: false })
  pin?.bringToFront()
}

async function checkDeviation(fix) {
  if (fix.coords.accuracy > 30 || !routePoints.length || rerouting || Date.now() < nextRerouteAt) return
  const position = L.CRS.EPSG3857.project(here)
  const meters = L.LineUtil.pointToSegmentDistance
  let distance = Infinity
  for (let i = 1; i < routePoints.length; i++) {
    distance = Math.min(distance, meters(position, routePoints[i - 1], routePoints[i]))
  }
  distance *= Math.cos(here.lat * Math.PI / 180)
  offRouteFixes = distance > 50 + fix.coords.accuracy ? offRouteFixes + 1 : 0
  if (offRouteFixes < 2) return

  rerouting = true
  offRouteFixes = 0
  nextRerouteAt = Date.now() + 30000
  navigationNotice.value = 'Detectamos un desvío. Recalculando la ruta.'
  try {
    const { data, status } = await api.post('/trips/' + trip.value.id + '/reroute/', {
      origin: here, route: trip.value.route
    })
    if (disposed) return
    if (status === 204) { navigationNotice.value = ''; return }
    if (trip.value.status !== 'active') {
      navigationNotice.value = ''
      return
    }
    // Only the route changes. Keep any status/name changes made during the query.
    trip.value = { ...trip.value, route: data.trip.route }
    showRoute(data.route)
    navigationNotice.value = 'Ruta actualizada hacia tu destino.'
  } catch (e) {
    if (!disposed && trip.value?.status === 'active') navigationNotice.value = errMsg(e)
  } finally {
    rerouting = false
  }
}

function onPos(p) {
  if (disposed || trip.value?.status !== 'active') return
  const firstFix = !gps.value
  gps.value = true
  here = { lat: p.coords.latitude, lng: p.coords.longitude }
  if (pin) pin.setLatLng([here.lat, here.lng]); else pin = dot(map, [here.lat, here.lng], '#60a5fa', 8)
  followPosition()
  if (firstFix) loadHazards()
  if (destination && p.coords.accuracy <= 25
      && L.latLng(here).distanceTo(destination) + p.coords.accuracy <= arrivalRadius) {
    if (!busy.value) setStatus('finished', true)
    return
  }
  checkDeviation(p)
}

function noGps() {
  if (disposed || trip.value?.status !== 'active') return
  gps.value = false
  offRouteFixes = 0
  pin?.remove()
  pin = null
  here = null
  resetHazards()
}

function startGps() {
  if (hazardTimer != null) return
  following.value = true
  initialZoom = true
  hazardTimer = setInterval(loadHazards, HAZARD_REFRESH_MS)
  if (navigator.geolocation) {
    watchId = navigator.geolocation.watchPosition(onPos, noGps, { enableHighAccuracy: true, timeout: 15000, maximumAge: 3000 })
  }
  else noGps()
}

function stopGps() {
  clearInterval(hazardTimer)
  hazardTimer = null
  here = null
  pin?.remove()
  pin = null
  if (watchId != null) navigator.geolocation.clearWatch(watchId)
  watchId = null
}

async function setStatus(s, arrived = false) {
  if (busy.value) return
  busy.value = true; err.value = ''
  try {
    const changes = s === 'finished' ? { status: s, arrived_at_destination: arrived } : { status: s }
    const { data } = await api.patch(`/trips/${trip.value.id}/`, changes)
    if (disposed) return
    sync(data)
    if (s === 'active') {
      gps.value = null
      startGps()
    } else {
      stopGps()
      offRouteFixes = 0
      navigationNotice.value = ''
      resetHazards()
        if (arrived && data.status === 'finished') notifyArrival()
        // Una llegada automática no debe cerrar un reporte en edición.
      if (s === 'finished' && route.path === `/recorrido/${data.id}`) {
        await router.replace({ path: '/', query: { recorrido: arrived ? 'llegada' : 'finalizado' } })
      }
    }
  } catch (e) {
    err.value = errMsg(e)
  } finally {
    busy.value = false
  }
}

onActivated(() => {
  map?.invalidateSize()
  followPosition()
})
onMounted(async () => {
  const tripId = route.params.id
  try {
    let snapshot = takeStartedTrip(tripId)
    if (!snapshot) {
      const { data } = await api.get(`/trips/${tripId}/`, { params: { include_route: 1 } })
      if (disposed) return
      const { route_detail, ...saved } = data
      // Compatibilidad con un servidor que aún no devuelve la geometría.
      const feature = route_detail || (await api.get(`/routes/${saved.route}/`)).data
      snapshot = { trip: saved, feature, at: Date.now() }
    }
    if (disposed) return
    sync(snapshot.trip)
    t0 = snapshot.at
    info.value = snapshot.feature.properties
    await nextTick()
    if (disposed) return
    map = createMap(el.value, { fitRoute: true })
    map.on('dragstart', () => { following.value = false })
    map.on('keydown', e => {
      if (e.originalEvent.key?.startsWith('Arrow')) following.value = false
    })
    map.on('zoomend', () => {
      if (following.value && here && map.getCenter().distanceTo(here) > 2) requestAnimationFrame(followPosition)
    })
    showRoute(snapshot.feature)
    tick = setInterval(() => { now.value = Date.now() }, 1000)
  } catch (e) {
    if (disposed) return
    if ([403, 404].includes(e.response?.status)) clearTrip(tripId)
    err.value = errMsg(e)
    return
  }
  if (!disposed && trip.value.status === 'active') startGps()
})
onBeforeUnmount(() => { disposed = true; clearInterval(tick); stopGps(); audio?.close(); map?.remove() })
</script>

<style scoped>
.trip-map{position:relative;min-width:0;isolation:isolate}
.trip-map .map{margin:0}
.recenter,:global(.trip-arrival){display:flex;align-items:center;justify-content:center;gap:.5rem;background:var(--card);color:var(--txt);font:inherit;font-weight:600;box-shadow:0 3px 14px #0006}
.recenter{position:absolute;right:12px;bottom:28px;z-index:999;border:1px solid #60a5fa;border-radius:24px;min-height:46px;padding:.6rem 1rem;cursor:pointer}
.recenter svg{color:#60a5fa}
:global(.trip-arrival){position:fixed;top:calc(1rem + env(safe-area-inset-top, 0px));left:50%;transform:translateX(-50%);z-index:2000;width:max-content;max-width:92vw;padding:1rem 1.4rem;color:var(--ok);border:1px solid currentColor;border-radius:14px;pointer-events:none;text-align:center}
@media(max-width:899px){
  .split{display:flex;flex-direction:column}
  .trip-map{order:-1;width:100%}
  .trip-map .map{height:clamp(260px,44dvh,480px)}
}
.namebar{justify-content:space-between;flex-wrap:nowrap}
.namebar .btn.sm{margin-top:0}
.tname{font-size:1.05rem;overflow-wrap:anywhere}
.clock{font:600 2.6rem/1.1 ui-monospace,Consolas,monospace;font-variant-numeric:tabular-nums;letter-spacing:.04em;margin:.9rem 0 .2rem}
.clock.off{color:var(--mut)}
</style>
