<template>
  <div class="page">
    <h1>¿A dónde pedaleamos?</h1>
    <p v-if="route.query.recorrido === 'llegada'" role="status">Llegaste a tu destino. Recorrido guardado.</p>
    <p v-else-if="route.query.recorrido === 'finalizado'" role="status">Recorrido guardado.</p>
    <p class="muted">Encuentra una ruta más segura por Bogotá.</p>
    <div class="split">
      <div class="card">
        <AddressInput id="origin" label="Origen" :model-value="origen" :selected="!!pO"
                      placeholder="Escribe una dirección o toca el mapa"
                      @focus="target = 'o'" @update:model-value="text => edit('o', text)" @choose="item => choose('o', item)" />
        <button type="button" class="btn ghost sm" :disabled="locating" @click="locate">{{ locating ? 'Obteniendo ubicación…' : 'Usar mi ubicación' }}</button>
        <AddressInput id="destination" label="Destino" :model-value="destino" :selected="!!pD"
                      placeholder="Parque de la 93, Bogotá"
                      @focus="target = 'd'" @update:model-value="text => edit('d', text)" @choose="item => choose('d', item)" />
        <label>Preferencia de ruta</label>
        <div class="seg">
          <button v-for="(l, k) in KINDS" :key="k" type="button" :class="{ on: pref === k }" @click="pref = k; preferenceTouched = true">{{ l }}</button>
        </div>
        <div v-if="roadOptions">
          <p class="muted">Al activar estos filtros se consultan los tramos en Valhalla.</p>
          <label class="row"><input v-model="avoidFastRoads" type="checkbox" style="width:auto" /> Evitar vías rápidas</label>
          <label class="row"><input v-model="avoidUnpaved" type="checkbox" style="width:auto" /> Evitar vías sin pavimentar</label>
        </div>
        <p v-else-if="roadOptions === false" class="muted">Los filtros de superficie y velocidad requieren el servicio avanzado de rutas.</p>
        <p v-if="err" class="err">{{ err }}</p>
        <button class="btn" :disabled="busy" @click="search">{{ busy ? 'Buscando…' : 'Buscar rutas' }}</button>
        <p class="muted small"><a href="https://datosabiertos.bogota.gov.co/dataset/placa-domiciliaria" target="_blank" rel="noopener noreferrer">Direcciones de Catastro Bogotá</a> · <a href="https://github.com/komoot/photon" target="_blank" rel="noopener noreferrer">Lugares de Photon / OpenStreetMap</a></p>
        <p class="muted">Toca el mapa para marcar el {{ target === 'o' ? 'origen' : 'destino' }}.</p>
      </div>
      <div ref="el" class="map"></div>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted, onBeforeUnmount } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import AddressInput from '../components/AddressInput.vue'
import { createMap, dot } from '../lib/map'
import { api, errMsg, KINDS, searchRoutes } from '../lib/api'

const route = useRoute(), router = useRouter()
const el = ref(null)
const origen = ref(''), destino = ref(''), pref = ref('safest')
const pO = ref(null), pD = ref(null)  
const target = ref('o')                
const roadOptions = ref(null), avoidFastRoads = ref(false), avoidUnpaved = ref(false)
const busy = ref(false), err = ref('')
const locating = ref(false)
let gpsRequest = 0
let preferenceTouched = false
let map
const pins = {}

function setPoint(which, lat, lng, text) {
  const color = which === 'o' ? '#34d399' : '#8b5cf6'
  if (which === 'o') { ++gpsRequest; locating.value = false; pO.value = { lat, lng }; origen.value = text } else { pD.value = { lat, lng }; destino.value = text }
  if (pins[which]) pins[which].setLatLng([lat, lng])
  else pins[which] = dot(map, [lat, lng], color)
}


function edit(which, text) {
  if (which === 'o') { ++gpsRequest; locating.value = false; pO.value = null; origen.value = text }
  else { pD.value = null; destino.value = text }
  pins[which]?.remove(); delete pins[which]
}

function locate() {
  err.value = ''
  if (!navigator.geolocation) { err.value = 'Tu navegador no permite obtener la ubicación. Márcala en el mapa.'; return }
  const request = ++gpsRequest
  locating.value = true
  navigator.geolocation.getCurrentPosition(
    (p) => {
      if (request !== gpsRequest) return
      setPoint('o', p.coords.latitude, p.coords.longitude, 'Mi ubicación actual')
      map.setView([p.coords.latitude, p.coords.longitude], 14)
      target.value = 'd'
    },
    () => {
      if (request !== gpsRequest) return
      locating.value = false
      err.value = 'No pudimos obtener tu ubicación. Márcala en el mapa.'
    },
    { timeout: 10000, maximumAge: 10000 }
  )
}

function choose(which, item) {
  setPoint(which, item.lat, item.lng, item.label)
  map.panTo([item.lat, item.lng])
  if (which === 'o') target.value = 'd'
}

async function search() {
  if (busy.value) return
  err.value = ''
  if (!pO.value || !pD.value) {
    const missing = !pO.value ? 'origen' : 'destino'
    err.value = `Selecciona una sugerencia para el ${missing} o márcalo en el mapa.`
    return
  }
  busy.value = true
  try {
    const ids = await searchRoutes({ origin: pO.value, destination: pD.value, preference: pref.value,
      origin_label: origen.value, destination_label: destino.value,
      avoid_fast_roads: avoidFastRoads.value, avoid_unpaved: avoidUnpaved.value })
    await router.push({ path: '/elegir', query: { ids } })
  } catch (e) {
    err.value = errMsg(e)
  } finally {
    busy.value = false
  }
}

onMounted(() => {
  map = createMap(el.value)
  api.get('/routes/capabilities/').then(({ data }) => {
    roadOptions.value = data.road_options
    if (!preferenceTouched) pref.value = data.preference || 'safest'
  }).catch(() => { roadOptions.value = false })
  map.on('click', (e) => {
    setPoint(target.value, e.latlng.lat, e.latlng.lng, 'Punto en el mapa')
    if (target.value === 'o') target.value = 'd'
  })
})
onBeforeUnmount(() => { ++gpsRequest; map?.remove() })
</script>

<style scoped>
.split > .card{position:relative;z-index:2}
.split > .map{z-index:1}
</style>
