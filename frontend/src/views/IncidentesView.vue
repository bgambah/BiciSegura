<template>
  <div class="page">
    <h1>Pedalea con información</h1>
    <p class="muted">Incidentes y zonas de riesgo para biciusuarios.</p>
    <div class="seg">
      <button v-for="(l, k) in TABS" :key="k" :class="{ on: tab === k }" @click="setTab(k)">{{ l }}</button>
    </div>
    <div v-if="tab === 'inc'" class="row">
      <details class="card">
        <summary>Tipos de incidente</summary>
        <label v-for="t in TYPES" :key="t.v" class="row">
          <input v-model="tipo" type="checkbox" :value="t.v" style="width:auto" @change="loadReports" /> {{ t.l }}
        </label>
      </details>
      <details class="card">
        <summary>Severidad</summary>
        <label v-for="(name, value) in SEVERITY" :key="value" class="row">
          <input v-model="severity" type="checkbox" :value="value" style="width:auto" @change="loadReports" /> {{ name }}
        </label>
      </details>
      <select v-model="dias" @change="loadReports">
        <option value="">Cualquier fecha</option>
        <option value="1">Hoy</option>
        <option value="7">Últimos 7 días</option>
        <option value="30">Últimos 30 días</option>
      </select>
    </div>
    <div class="split rev">
      <div ref="el" class="map"></div>
      <div>
        <p v-if="msg" class="muted">{{ msg }}</p>
        <template v-if="tab === 'inc'">
          <div v-if="sel" class="card">
            <b>{{ label(sel.type) }}</b> <span class="sev">Severidad {{ SEVERITY[sel.severity]?.toLowerCase() }}</span>
            <p>Estado: {{ REPORT_STATE[sel.state] }}</p>
            <p>{{ sel.description || 'Sin descripción' }}</p>
            <p class="muted">Reportado {{ reportAge(sel.created_at) }} · {{ new Date(sel.created_at).toLocaleString('es-CO') }}</p>
            <div class="row">
              <button class="btn ghost sm" :class="{ chosen: sel.my_vote === 'confirm' }" :disabled="sel.is_mine || busy || wait > 0" @click="vote('confirm')">Sigue ocurriendo ({{ sel.confirmation_count }})</button>
              <button class="btn ghost sm" :class="{ chosen: sel.my_vote === 'solve' }" :disabled="sel.is_mine || busy || wait > 0" @click="vote('solve')">Ya se solucionó ({{ sel.solved_count }})</button>
            </div>
            <p v-if="sel.is_mine" class="muted">Otros ciclistas pueden votar en tu reporte.</p>
            <p v-else-if="wait > 0" class="muted">
              {{ sel.my_vote ? `Votaste «${VOTE_LABEL[sel.my_vote]}».` : 'Ya votaste en este reporte.' }}
              Podrás votar de nuevo en {{ Math.ceil(wait / 60000) }} min.
            </p>
            <p v-else class="muted">Puedes votar una opción por hora en cada incidente.</p>
            <form v-if="flagging" @submit.prevent="flagReport">
              <label for="flag-reason">Motivo de la denuncia</label>
              <textarea id="flag-reason" v-model.trim="flagReason" maxlength="250" rows="2" required />
              <div class="row">
                <button class="btn sm" :disabled="busy">Enviar denuncia</button>
                <button type="button" class="btn ghost sm" @click="flagging = false">Cancelar</button>
              </div>
            </form>
            <button v-else-if="!sel.is_mine" class="btn ghost sm" @click="flagging = true">Denunciar reporte</button>

          </div>
          <p v-else-if="empty" class="muted" role="status">No hay incidentes que coincidan con los filtros.</p>
          <p v-else class="muted">{{ count }} incidentes activos. Toca un marcador para ver el detalle.</p>
          <router-link to="/reportar" class="btn">Reportar un incidente</router-link>
        </template>
        <template v-else-if="tab === 'heat'">
          <p class="muted">Las zonas más oscuras concentran más incidentes de los últimos 14 días.</p>
          <p v-if="empty" class="muted">No hay incidentes recientes.</p>
        </template>
        <template v-else-if="tab === 'zonas'">
          <p class="muted">Las zonas en rojo son sectores con índice de seguridad bajo, calculado con los incidentes activos.</p>
          <p v-if="empty" class="muted">Por ahora no hay zonas inseguras. Cuando se acumulen reportes aparecerán aquí.</p>
        </template>
        <template v-else>
          <p class="muted">Los tramos en verde son ciclorrutas. Mueve el mapa para ver las de otra zona.</p>
          <p class="muted"><a href="https://datosabiertos.bogota.gov.co/dataset/cicloruta-bogota-d-c" target="_blank" rel="noopener noreferrer">Fuente: IDU · Datos Abiertos Bogotá</a> · CC BY 4.0</p>
          <p v-if="empty" class="muted">No hay ciclorrutas registradas en esta zona del mapa.</p>
        </template>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onBeforeUnmount } from 'vue'
import { useRoute } from 'vue-router'
import { TYPES, SEVERITY, iconFor, createMap, L } from '../lib/map'
import { api, errMsg } from '../lib/api'

const route = useRoute()
const TABS = { inc: 'Incidentes', zonas: 'Zonas inseguras', heat: 'Calor', bici: 'Ciclorrutas' }
const REPORT_STATE = { active: 'Activo', resolved: 'Resuelto', expired: 'Expirado', moderated: 'Moderado' }
const el = ref(null), tab = ref('inc'), tipo = ref([]), dias = ref(''), severity = ref([])
const sel = ref(null), count = ref(0), busy = ref(false), msg = ref(''), empty = ref(false)
const flagging = ref(false), flagReason = ref('')
let map, layer, timer, clock, revision = 0

// Cada usuario vota una opción por hora en cada incidente: el servidor dice cuántos segundos faltan
const VOTE_LABEL = { confirm: 'Sigue ocurriendo', solve: 'Ya se solucionó' }
const now = ref(Date.now()), unlockAt = ref(0)
const wait = computed(() => Math.max(0, unlockAt.value - now.value))   // milisegundos que faltan
function lock(secs) { now.value = Date.now(); unlockAt.value = now.value + (secs || 0) * 1000 }

const label = (v) => TYPES.find((t) => t.v === v)?.l || v

function reportAge(created) {
  const minutes = Math.max(0, Math.floor((now.value - new Date(created).getTime()) / 60000))
  if (minutes < 1) return 'hace menos de un minuto'
  if (minutes < 60) return `hace ${minutes} min`
  if (minutes < 1440) return `hace ${Math.floor(minutes / 60)} h`
  return `hace ${Math.floor(minutes / 1440)} d`
}

function clear() {
  if (layer) { map.removeLayer(layer); layer = null }
  sel.value = null; msg.value = ''; empty.value = false
  flagging.value = false; flagReason.value = ''
}

async function loadReports() {
  const request = ++revision
  clear()
  try {
    const { data } = await api.get('/reports/', { params: { type: tipo.value.join(',') || undefined, days: dias.value || undefined, severity: severity.value.join(',') || undefined } })
    if (request !== revision) return
    const feats = data.features || []
    count.value = feats.length
    empty.value = !feats.length
    layer = L.geoJSON(feats, {
      pointToLayer: (f, ll) => L.marker(ll, { icon: iconFor(f.properties.type) }),
      onEachFeature: (f, l) => l.on('click', () => {
        f.properties.id = f.id ?? f.properties.id
        sel.value = f.properties
        flagging.value = false; flagReason.value = ''
        lock(f.properties.vote_wait_s)
        msg.value = ''
      })
    }).addTo(map)
  } catch (e) { if (request === revision) msg.value = errMsg(e) }
}

async function vote(kind) {
  const id = sel.value.id
  busy.value = true; msg.value = ''
  try {
    const { data } = await api.post(`/reports/${id}/${kind}/`)
    if (sel.value?.id !== id) return
    if (data.properties.state !== 'active') {
      await loadReports()   // el incidente se resolvió: sale del mapa
      msg.value = 'Con tu voto el incidente quedó como solucionado.'
    } else {
      Object.assign(sel.value, data.properties)
      lock(data.properties.vote_wait_s)
      msg.value = kind === 'confirm' ? 'Gracias, registramos que sigue ocurriendo.' : 'Gracias, registramos tu voto.'
    }
  } catch (e) {
    msg.value = errMsg(e)   // por ejemplo, si ya votaste en la última hora
    if (e.response?.status === 429) lock(e.response.data.retry_after_s)
  } finally {
    busy.value = false
  }
}

async function flagReport() {
  busy.value = true
  msg.value = ''
  try {
    const { data } = await api.post('/reports/' + sel.value.id + '/flag/', { reason: flagReason.value })
    msg.value = data.detail
    flagReason.value = ''
    flagging.value = false
  } catch (e) {
    msg.value = errMsg(e)
  } finally {
    busy.value = false
  }
}

async function loadZones() {
  const request = ++revision
  clear()
  try {
    const { data } = await api.get('/zones/unsafe/', { params: { heat: tab.value === 'heat' ? 1 : undefined } })
    if (request !== revision) return
    const feats = data.features || []
    empty.value = !feats.length
    layer = L.geoJSON(feats, {
      style: (f) => ({ color: '#f87171', weight: 1, fillColor: '#f87171',
        fillOpacity: tab.value === 'heat' ? Math.min(0.85, 0.15 + f.properties.reports / 12) : 0.35 }),
      onEachFeature: (f, l) => {
        const i = f.properties?.safety_index ?? f.properties?.index
        if (tab.value === 'heat') { l.bindPopup(f.properties.reports + ' incidentes recientes'); return }
        l.bindPopup(Number.isFinite(+i) && i !== null ? `Índice de seguridad: ${Math.round(+i)}` : 'Zona con índice de seguridad bajo')
      }
    }).addTo(map)
  } catch (e) { if (request === revision) msg.value = errMsg(e) }
}

let coverage, pending
function cancelBikeways() {
  clearTimeout(timer)
  pending?.controller.abort()
  pending = null
}

async function loadBikeways() {
  const bounds = map.getBounds()
  msg.value = ''
  if (coverage?.contains(bounds)) return
  // Pedir un margen permite acercar o desplazar sin volver a descargar los mismos tramos.
  const area = bounds.pad(0.25)
  const controller = new AbortController()
  pending = { controller, area }
  const request = ++revision
  try {
    const { data } = await api.get('/bikeways/', {
      params: { bbox: area.toBBoxString() }, signal: controller.signal
    })
    if (request !== revision || controller.signal.aborted) return
    const feats = data.features
    const next = L.geoJSON(feats, {
      style: { color: '#10b981', weight: 3, opacity: 0.95, fillOpacity: 0.45, smoothFactor: 0.5 },
      onEachFeature: (f, l) => {
        if (!f.properties?.name) return
        const d = document.createElement('div')
        d.textContent = f.properties.name
        l.bindPopup(d)
      }
    }).addTo(map)
    // Mantener la capa anterior hasta que el reemplazo esté en el mapa.
    if (layer) map.removeLayer(layer)
    layer = next
    coverage = area
    empty.value = !feats.length
  } catch (e) {
    if (request === revision && !controller.signal.aborted) msg.value = errMsg(e)
  } finally {
    if (pending?.controller === controller) pending = null
  }
}

function setTab(k) {
  if (tab.value === k && k === 'bici') {
    if (msg.value) loadBikeways()
    return
  }
  cancelBikeways()
  coverage = null
  tab.value = k
  if (k === 'inc') loadReports()
  else if (k === 'zonas' || k === 'heat') loadZones()
  else { clear(); loadBikeways() }
}

onMounted(() => {
  map = createMap(el.value)
  if (route.query.type === 'accident') tipo.value = ['accident']
  const lat = Number(route.query.lat), lng = Number(route.query.lng)
  if (Number.isFinite(lat) && Number.isFinite(lng)) map.setView([lat, lng], 15)
  map.on('moveend', () => {
    if (tab.value !== 'bici') return
    if (pending?.area.contains(map.getBounds())) return
    cancelBikeways()
    timer = setTimeout(loadBikeways, 150)
  })
  clock = setInterval(() => { now.value = Date.now() }, 15000)
  loadReports()
})
onBeforeUnmount(() => { ++revision; cancelBikeways(); clearInterval(clock); map?.remove() })
</script>

<style scoped>
.sev{color:var(--bad);font-size:.8rem;margin-left:.5rem}
.btn.chosen{border-color:var(--acc);background:var(--sel)}
.row{margin-top:.2rem}
.row select{flex:1;min-width:140px}
</style>
