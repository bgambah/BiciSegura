<template>
  <div class="address-input">
    <label :for="id">{{ label }}</label>
    <input
      :id="id" :value="modelValue" :placeholder="placeholder" maxlength="120"
      autocomplete="off" role="combobox" aria-autocomplete="list"
      :aria-controls="listId" :aria-expanded="open && !!options.length"
      :aria-activedescendant="active >= 0 && open ? optionId(active) : undefined"
      @input="change" @focus="focus" @blur="close" @keydown="navigate"
    />
    <p v-if="open && status" class="muted address-status" role="status">{{ status }}</p>
    <ul v-show="open && options.length" :id="listId" class="address-options" role="listbox" :aria-label="label">
      <li v-for="(item, index) in options" :id="optionId(index)" :key="index" role="option"
          :aria-selected="active === index" @mousedown.prevent @click="choose(item)">
        {{ item.label }}
        <span v-if="item.approximate" class="muted"> · ubicación aproximada</span>
      </li>
    </ul>
  </div>
</template>

<script setup>
import { computed, ref, onBeforeUnmount } from 'vue'
import { api, cachedAddresses, matchingAddresses, errMsg } from '../lib/api'

const props = defineProps({
  id: String, label: String, placeholder: String, modelValue: String, selected: Boolean
})
const emit = defineEmits(['update:modelValue', 'focus', 'choose'])
const open = ref(false), options = ref([]), active = ref(-1), status = ref('')
const listId = computed(() => props.id + '-suggestions')
const optionId = (index) => listId.value + '-' + index
let timer, pending

function close() {
  clearTimeout(timer)
  pending?.abort()
  open.value = false
  active.value = -1
  options.value = []
  status.value = ''
}

function showResults(results) {
  options.value = results
  status.value = results.length ? '' : 'Sin coincidencias. Puedes marcar el punto en el mapa.'
}

// Solo ante un fallo del proveedor en Django. No reenviar JWT, cookies ni la URL de la página.
async function photonBackup(q, signal) {
  const params = new URLSearchParams({ q, bbox: '-74.45,3.73,-73.98,4.84', lat: '4.65', lon: '-74.09', limit: '6' })
  const response = await fetch('https://photon.komoot.io/api/?' + params, {
    signal, credentials: 'omit', referrerPolicy: 'no-referrer', cache: 'no-store'
  })
  if (!response.ok) throw new Error('Photon')
  const { features } = await response.json()
  const results = []
  for (const feature of features) {
    const [lng, lat] = feature.geometry?.coordinates || []
    const p = feature.properties || {}
    if (!Number.isFinite(lat) || !Number.isFinite(lng) || lat < 3.73 || lat > 4.84 || lng < -74.45 || lng > -73.98) continue
    if (p.countrycode !== 'CO' || !/bogot[áa]/i.test([p.city, p.state, p.county].join(' '))) continue
    const street = [p.street, p.housenumber].filter(Boolean).join(' ')
    if (!street && !p.name) continue
    const label = [...new Set([p.name, street, p.district, p.city || 'Bogotá'].filter(Boolean))].join(', ')
    results.push({ label, lat, lng, source: 'photon', approximate: /\d/.test(q) })
  }
  return results
}

async function suggestions(q, request) {
  const signal = request.signal
  try {
    const { data } = await api.get('/addresses/suggest/', { params: { q }, signal, timeout: 5500 })
    return data
  } catch (error) {
    if (signal.aborted || error.response?.status !== 503 || !error.response.data?.detail?.startsWith('Las sugerencias')) throw error
    const backup = new AbortController()
    const cancel = () => backup.abort()
    signal.addEventListener('abort', cancel, { once: true })
    const timeout = setTimeout(cancel, 3500)
    try { return await photonBackup(q, backup.signal) }
    catch { throw error }
    finally {
      clearTimeout(timeout)
      signal.removeEventListener('abort', cancel)
    }
  }
}

function queue(text) {
  close()
  const q = (text || '').trim().replace(/\s+/gu, ' ')
  if (q.length < 3) return
  open.value = true
  const cached = cachedAddresses(q)
  if (cached !== undefined) {
    showResults(cached)
    return
  }
  const matches = matchingAddresses(q)
  if (matches.length) showResults(matches)
  else status.value = 'Buscando direcciones…'
  const incomplete = /^(?:calle|carrera|cra|avenida|diagonal|transversal)$/i.test(q) || /[#-]$/.test(q)
  timer = setTimeout(async () => {
    const request = new AbortController()
    pending = request
    try {
      const data = await suggestions(q, request)
      if (request.signal.aborted) return
      cachedAddresses(q, data)
      // No cambiar la opción seleccionada con el teclado mientras llega la respuesta.
      if (active.value < 0) showResults(data)
    } catch (error) {
      if (!request.signal.aborted && !matches.length) status.value = errMsg(error)
    } finally {
      if (pending === request) pending = undefined
    }
  }, incomplete ? 350 : 150)
}

function focus() {
  emit('focus')
  if (!props.selected) queue(props.modelValue)
}

function change(event) {
  const text = event.target.value
  emit('update:modelValue', text)
  queue(text)
}

function choose(item) {
  emit('choose', item)
  close()
}

function navigate(event) {
  if (event.key === 'Escape') { close(); return }
  if (!open.value || !options.value.length) return
  const length = options.value.length
  if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    event.preventDefault()
    active.value = event.key === 'ArrowDown'
      ? (active.value + 1) % length
      : (active.value <= 0 ? length - 1 : active.value - 1)
    document.getElementById(optionId(active.value))?.scrollIntoView({ block: 'nearest' })
  } else if (event.key === 'Enter' && active.value >= 0) {
    event.preventDefault()
    choose(options.value[active.value])
  }
}

onBeforeUnmount(close)
</script>

<style scoped>
.address-input{position:relative}
.address-status{position:absolute;z-index:9;top:100%;left:0;right:0;background:var(--card);padding:.5rem;margin:0;font-size:.85rem;pointer-events:none}
.address-options{position:absolute;z-index:10;top:100%;left:0;right:0;margin:.1rem 0;padding:.3rem;list-style:none;max-height:18rem;overflow:auto;background:var(--card);border:1px solid var(--line);border-radius:10px;box-shadow:0 8px 24px #0006}
.address-options li{padding:.65rem;border-radius:6px;cursor:pointer}
.address-options li:hover,.address-options li[aria-selected=true]{background:var(--sel)}
</style>
