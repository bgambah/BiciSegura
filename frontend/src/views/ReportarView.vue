<template>
  <div class="page">
    <h1>Cuidémonos en la vía</h1>
    <p class="muted">Tu reporte ayuda a otros biciusuarios.</p>
    <router-link v-if="tripPath" :to="tripPath" replace class="btn ghost sm">Volver al recorrido</router-link>
    <div class="split">
      <div>
        <label>1 · ¿Qué ocurrió?</label>
        <div class="grid">
          <button v-for="t in TYPES" :key="t.v" class="opt" :class="{ on: form.type === t.v }" @click="form.type = t.v; duplicate = null">
            <img :src="t.icon" alt="" width="24" height="31" />{{ t.l }}
          </button>
        </div>
        <label>2 · Severidad</label>
        <div class="grid">
          <button v-for="(l, v) in SEVERITY" :key="v" class="opt" :class="{ on: form.severity === v }" @click="form.severity = v">{{ l }}</button>
        </div>
      </div>
      <div>
        <label>3 · Ubicación</label>
        <div ref="el" class="map" style="margin-top:0"></div>
        <p class="muted">{{ pos ? 'Ubicación marcada.' : 'Toca el mapa para marcar dónde ocurrió.' }}</p>
        <button class="btn ghost" :disabled="locating || busy" @click="locate">{{ locating ? 'Obteniendo ubicación…' : 'Usar mi ubicación' }}</button>
        <label>Descripción</label>
        <textarea v-model="form.description" rows="3" maxlength="1000" placeholder="Cuenta qué ocurrió"></textarea>
        <p v-if="err" class="err" role="alert">{{ err }}</p>
        <button class="btn" :disabled="!pos || busy || locating || !form.description.trim()" @click="send(false)">{{ busy ? 'Enviando…' : 'Enviar reporte' }}</button>
        <div v-if="duplicate" class="card">
          <p>{{ duplicate.properties.description }}</p>
          <button v-if="!duplicate.properties.is_mine" class="btn sm" :disabled="busy" @click="confirmExisting">Confirmar que sigue ocurriendo</button>
          <button class="btn ghost sm" :disabled="busy" @click="send(true)">Enviar un reporte distinto</button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { tripPath } from '../lib/currentTrip'
import { ref, onMounted, onBeforeUnmount, watch } from 'vue'
import { useRouter } from 'vue-router'
import { TYPES, SEVERITY, iconFor, createMap, L } from '../lib/map'
import { api, errMsg } from '../lib/api'

const router = useRouter()
const el = ref(null), pos = ref(null), err = ref('')
const busy = ref(false), duplicate = ref(null)
const form = ref({ type: 'theft', severity: 'medium', description: '' })
const locating = ref(false)
let map, marker, gpsRequest = 0

function place(lat, lng) {
  ++gpsRequest
  locating.value = false
  err.value = ''
  duplicate.value = null
  pos.value = { lat, lng }
  if (marker) marker.setLatLng([lat, lng])
  else marker = L.marker([lat, lng], { icon: iconFor(form.value.type) }).addTo(map)
}
function locate() {
  if (!navigator.geolocation) { err.value = 'Este dispositivo no ofrece GPS.'; return }
  const request = ++gpsRequest
  locating.value = true
  navigator.geolocation.getCurrentPosition(
    ({ coords }) => {
      if (!map || request !== gpsRequest) return
      place(coords.latitude, coords.longitude)
      map.setView([coords.latitude, coords.longitude], 15)
    },
    () => {
      if (!map || request !== gpsRequest) return
      locating.value = false
      err.value = 'No pudimos obtener tu ubicación. Márcala en el mapa.'
    },
    { timeout: 10000, maximumAge: 10000 }
  )
}
async function send(allowDuplicate) {
  if (busy.value) return
  busy.value = true
  err.value = ''
  try {
    await api.post('/reports/', {
      type: 'Feature', allow_duplicate: allowDuplicate,
      geometry: { type: 'Point', coordinates: [pos.value.lng, pos.value.lat] },
      properties: { ...form.value }
    })
    if (map) await router.replace(tripPath.value || '/incidentes')
  } catch (e) {
    if (e.response?.status === 401) return router.push('/login') // sesión vencida
    duplicate.value = e.response?.data?.duplicate || null
    const seconds = e.response?.status === 429 ? e.response.data?.retry_after_s : 0
    const available = new Date(Date.now() + seconds * 1000)
    err.value = seconds
      ? `${errMsg(e)} Podrás volver a reportar a las ${available.toLocaleTimeString('es-CO')}.`
      : errMsg(e)
  } finally {
    busy.value = false
  }
}

async function confirmExisting() {
  busy.value = true
  err.value = ''
  try {
    const id = duplicate.value.id ?? duplicate.value.properties.id
    await api.post('/reports/' + id + '/confirm/')
    if (map) await router.replace(tripPath.value || '/incidentes')
  } catch (e) {
    err.value = errMsg(e)
  } finally {
    busy.value = false
  }
}
watch(() => form.value.type, (t) => marker?.setIcon(iconFor(t)))
onMounted(() => { map = createMap(el.value); map.on('click', (e) => place(e.latlng.lat, e.latlng.lng)) })
onBeforeUnmount(() => { map?.remove(); map = null })
</script>

<style scoped>
@media(min-width:900px){.map{height:360px}}
</style>
