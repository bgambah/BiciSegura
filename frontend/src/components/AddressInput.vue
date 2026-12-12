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
      const { data } = await api.get('/addresses/suggest/', { params: { q }, signal: request.signal, timeout: 5500 })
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
