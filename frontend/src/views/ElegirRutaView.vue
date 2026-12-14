<template>
  <div class="page">
    <h1>Elige tu ruta</h1>
    <p class="muted">Compara las opciones y decide cómo pedalear.</p>
    <p v-if="err" class="err">{{ err }} <router-link to="/">Volver a buscar</router-link></p>
    <p v-if="!err && !routes.length" role="status">Cargando alternativas…</p>
    <div class="split">
      <div>
        <button v-for="(r, i) in routes" :key="r.id" class="card rcard" :class="{ on: i === cur }" @click="pick(i)">
          <b>{{ r.kinds.map(kind => (KINDS[kind] || 'Alternativa')).join(' · ') }}</b>
          <span v-if="i === 0" class="tag">Tu preferencia</span>
          <div class="stats">
            <span><b>{{ minText(r.p.duration_s) }}</b><span class="muted">tiempo</span></span>
            <span><b>{{ kmText(r.p.distance_m) }}</b><span class="muted">distancia</span></span>
            <span><b :class="tone(r.p.safety_index)">{{ r.p.safety_index }}/100</b><span class="muted">seguridad</span></span>
          </div>
          <span class="muted">{{ r.p.bikeway_pct == null ? 'Cobertura de ciclorrutas sin datos' : `${r.p.bikeway_pct}% estimado por ciclorruta` }}</span>
          <span v-if="r.p.ascent_m != null" class="muted"> · ↑ {{ r.p.ascent_m }} m de subida</span>
        </button>
        <p v-if="routes.some((r) => r.p.ascent_m != null)" class="muted">El tiempo incluye el efecto de las pendientes mayores al 5 %. Datos de elevación: <a href="https://open-meteo.com/" target="_blank" rel="noopener noreferrer">Open-Meteo</a> (Copernicus DEM).</p>
        <p class="muted">El índice usa los incidentes activos registrados por la comunidad. Rutas de <a href="https://routing.openstreetmap.de/about.html" target="_blank" rel="noopener noreferrer">OSRM/FOSSGIS</a> · <a href="https://www.openstreetmap.org/fixthemap" target="_blank" rel="noopener noreferrer">Corregir el mapa</a>.</p>
        <label class="row"><input v-model="bikewaysVisible" style="width:auto" type="checkbox" @change="loadBikeways" /> Mostrar ciclorrutas oficiales</label>
        <label class="row"><input v-model="heatVisible" style="width:auto" type="checkbox" @change="loadHeat" /> Mostrar calor de incidentes recientes</label>
        <p v-if="heatNotice" class="muted" role="status">{{ heatNotice }}</p>
        <button v-if="routes.length" class="btn ghost" type="button" :disabled="favoriteBusy" @click="toggleFavorite">
          {{ routes[cur].p.is_favorite ? 'Quitar de favoritas' : 'Guardar ruta como favorita' }}
        </button>
        <p v-if="favoriteError" class="err" role="alert">{{ favoriteError }}</p>
        <p v-if="layerNotice" class="muted" role="status">{{ layerNotice }}</p>
        <p v-if="startErr" class="err">{{ startErr }}</p>
        <button class="btn" :disabled="!routes.length || busy" @click="start">{{ busy ? 'Iniciando…' : 'Iniciar recorrido' }}</button>
        <router-link to="/" class="btn ghost">Cambiar origen o destino</router-link>
      </div>
      <div ref="el" class="map"></div>
    </div>
  </div>
</template>

<script setup>
import { startTrip } from '../lib/currentTrip'
import { ref, onMounted, onBeforeUnmount } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { createMap, dot, L } from '../lib/map'
import { api, errMsg, KINDS, kmText, minText, tone, loadRouteChoices } from '../lib/api'

const route = useRoute(), router = useRouter()
const el = ref(null), routes = ref([]), cur = ref(0)
const err = ref(''), startErr = ref(''), busy = ref(false)
let layerTimer
let map, lines = [], disposed = false, bikewayLayer, bikewayRequest = 0, heatLayer, heatRequest = 0
const bikewaysVisible = ref(false), layerNotice = ref('')
const heatVisible = ref(false), heatNotice = ref('')
const favoriteBusy = ref(false), favoriteError = ref('')
const COLORS = { safest: '#34d399', fastest: '#fbbf24', bikeways: '#a78bfa' }

const toLatLng = (coords) => coords.map(([lng, lat]) => [lat, lng])

function draw() {
  routes.value.forEach((r, i) => {
    const sel = i === cur.value
    const line = L.polyline(toLatLng(r.geometry.coordinates), {
      color: COLORS[r.p.kind] || '#8b5cf6', weight: sel ? 7 : 4, opacity: sel ? 1 : 0.45
    }).addTo(map)
    line.on('click', () => pick(i))
    if (sel) line.bringToFront()
    lines.push(line)
  })
}

function pick(i) {
  if (busy.value) return
  lines[cur.value].setStyle({ weight: 4, opacity: 0.45 })
  cur.value = i
  lines[i].setStyle({ weight: 7, opacity: 1 }).bringToFront()
  map.fitBounds(lines[i].getBounds(), { padding: [30, 30], animate: false })
}

async function loadBikeways() {
  const request = ++bikewayRequest
  bikewayLayer?.remove()
  bikewayLayer = null
  layerNotice.value = ''
  if (!bikewaysVisible.value) return
  try {
    const { data } = await api.get('/bikeways/', { params: { bbox: map.getBounds().toBBoxString() } })
    if (disposed || request !== bikewayRequest) return
    bikewayLayer = L.geoJSON(data, { interactive: false, style: { color: '#34d399', opacity: 0.5, weight: 3 } }).addTo(map)
    bikewayLayer.bringToBack()
    if (!data.features?.length) layerNotice.value = 'No hay ciclorrutas oficiales cargadas en esta zona.'
  } catch (e) {
    if (!disposed && request === bikewayRequest) layerNotice.value = errMsg(e)
  }
}

async function loadHeat() {
  const request = ++heatRequest
  heatLayer?.remove()
  heatLayer = null
  heatNotice.value = ''
  if (!heatVisible.value) return
  try {
    const { data } = await api.get('/zones/unsafe/', { params: { heat: 1, bbox: map.getBounds().toBBoxString() } })
    if (disposed || request !== heatRequest) return
    heatLayer = L.geoJSON(data, {
      style: (feature) => ({
        color: '#f87171', weight: 1, fillOpacity: Math.min(0.75, 0.15 + feature.properties.reports / 12)
      }),
      onEachFeature: (feature, layer) => layer.bindPopup(`${feature.properties.reports} incidentes recientes`)
    }).addTo(map)
    heatLayer.bringToBack()
    if (!data.features.length) heatNotice.value = 'No hay incidentes recientes en esta zona.'
  } catch (error) {
    if (!disposed && request === heatRequest) heatNotice.value = errMsg(error)
  }
}

async function toggleFavorite() {
  const selected = routes.value[cur.value]
  const previous = selected.p.is_favorite
  selected.p.is_favorite = !previous
  favoriteBusy.value = true
  favoriteError.value = ''
  try {
    const { data } = await api.patch(`/routes/${selected.id}/`, { is_favorite: selected.p.is_favorite })
    selected.p.is_favorite = data.is_favorite
  } catch (error) {
    selected.p.is_favorite = previous
    favoriteError.value = errMsg(error)
  } finally {
    favoriteBusy.value = false
  }
}

async function start() {
  if (busy.value) return
  const choice = routes.value[cur.value]
  busy.value = true; startErr.value = ''
  try {
    const { data } = await api.post('/trips/', { route: choice.id })
    if (disposed) return
    startTrip(data, choice)
    await router.push(`/recorrido/${data.id}`)
  } catch (e) {
    startErr.value = errMsg(e)
  } finally {
    busy.value = false
  }
}

onMounted(async () => {
  void import('./RecorridoView.vue').catch(() => {})
  map = createMap(el.value)
  map.on('moveend', () => {
    clearTimeout(layerTimer)
    layerTimer = setTimeout(() => {
      if (bikewaysVisible.value) loadBikeways()
      if (heatVisible.value) loadHeat()
    }, 180)
  })
  const ids = String(route.query.ids || '')
  if (!ids) { err.value = 'No hay rutas para mostrar.'; return }
  try {
    const features = await loadRouteChoices(ids)
    if (disposed) return
    const unique = new Map()
    features.forEach((data) => {
      const key = JSON.stringify(data.geometry.coordinates)
      const kind = data.properties.kind
      if (unique.has(key)) unique.get(key).kinds.push(kind)
      else unique.set(key, { id: data.id ?? data.properties.id, geometry: data.geometry, p: data.properties, kinds: [kind] })
    })
    routes.value = [...unique.values()]
  } catch (e) { err.value = errMsg(e); return }
  if (!routes.value.length) { err.value = "No hay rutas para mostrar."; return }
  const c = routes.value[0].geometry.coordinates
  const [a, b] = [c[0], c[c.length - 1]]
  dot(map, [a[1], a[0]], '#34d399'); dot(map, [b[1], b[0]], '#8b5cf6')
  draw()
  pick(0)
})
onBeforeUnmount(() => { disposed = true; clearTimeout(layerTimer); map?.remove() })
</script>
