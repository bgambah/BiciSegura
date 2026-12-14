<template>
  <div class="page">
    <h1>Tu perfil</h1>

      <p v-if="!loaded" role="status">Cargando perfil…</p>
      <p v-if="err" class="err" role="alert">{{ err }}</p>
      <p v-if="message" role="status">{{ message }}</p>
      <div v-if="me" class="card" style="margin-top:1rem">
        <b>{{ me.full_name }}</b><span class="tag">{{ ROLE[me.role] || me.role }}</span>
        <p class="muted">{{ me.email }}</p>
        <p v-if="me.bicycle_type || me.fitness_level" class="muted">
          {{ [me.bicycle_type, FITNESS[me.fitness_level]].filter(Boolean).join(' · ') }}
        </p>
        <p class="muted">Preferencia de ruta: {{ KINDS[me.route_preference] }}</p>
        <button v-if="!editing" type="button" class="btn ghost sm" @click="editProfile">Editar perfil</button>
        <form v-else @submit.prevent="saveProfile">
          <label for="profile-name">Nombre completo</label>
          <input id="profile-name" v-model.trim="profile.full_name" maxlength="100" autocomplete="name" required />
          <label for="profile-email">Correo electrónico</label>
          <input id="profile-email" v-model.trim="profile.email" type="email" maxlength="254" autocomplete="email" required />
          <template v-if="profile.email !== me.email">
            <label for="profile-password">Contraseña actual</label>
            <input id="profile-password" v-model="profile.current_password" type="password" autocomplete="current-password" required />
          </template>
          <label for="profile-bicycle">Tipo de bicicleta (opcional)</label>
          <input id="profile-bicycle" v-model.trim="profile.bicycle_type" maxlength="40" />
          <label for="profile-fitness">Condición física (opcional)</label>
          <select id="profile-fitness" v-model="profile.fitness_level">
            <option value="">Sin definir</option>
            <option v-for="(label, key) in FITNESS" :key="key" :value="key">{{ label }}</option>
          </select>
          <label for="profile-preference">Preferencia de ruta</label>
          <select id="profile-preference" v-model="profile.route_preference">
            <option v-for="(label, key) in KINDS" :key="key" :value="key">{{ label }}</option>
          </select>
          <div class="row">
            <button class="btn sm" :disabled="busy">Guardar perfil</button>
            <button class="btn ghost sm" type="button" :disabled="busy" @click="editing = false">Cancelar</button>
          </div>
        </form>
        <div class="stats profile-stats">
          <span><b>{{ me.points }}</b><span class="muted">puntos</span></span>
          <span><b>{{ me.reputation }}</b><span class="muted">reputación</span></span>
          <span><b>{{ me.reports_count }}</b><span class="muted">reportes</span></span>
          <span><b>{{ me.trips_count }}</b><span class="muted">recorridos</span></span>
          <span><b>{{ new Date(me.created_at).toLocaleDateString('es-CO') }}</b><span class="muted">miembro desde</span></span>
        </div>
      </div>

      <h2>Rutas favoritas</h2>
      <p v-if="loaded && !favorites.length" class="muted">Guarda una ruta desde la comparación para encontrarla aquí.</p>
      <RouterLink v-for="favorite in favorites" :key="favorite.id" class="card rcard"
                  :to="{ path: '/elegir', query: { ids: String(favorite.id) } }">
        <b>{{ favorite.origin_label || 'Origen en el mapa' }} → {{ favorite.destination_label || 'Destino en el mapa' }}</b>
        <div class="muted">{{ KINDS[favorite.kind] || 'Alternativa' }} · {{ kmText(favorite.distance_m) }}</div>
      </RouterLink>
      <h2>Búsquedas recientes</h2>
      <p v-if="loaded && !searches.length" class="muted">Todavía no tienes búsquedas guardadas.</p>
      <RouterLink v-for="item in searches" :key="item.id" class="card rcard"
                  :to="{ path: '/elegir', query: { ids: item.route_ids.join(',') } }">
        <b>{{ item.origin_label || 'Origen en el mapa' }} → {{ item.destination_label || 'Destino en el mapa' }}</b>
        <div class="muted">{{ new Date(item.created_at).toLocaleString('es-CO') }}</div>
      </RouterLink>
      <h2>Recorridos recientes</h2>
      <p v-if="loaded && !trips.length" class="muted">Aún no has hecho recorridos. Busca una ruta para empezar.</p>
      <p v-else-if="trips.length" class="muted">Toca un recorrido para verlo o cambiarle el nombre.</p>
      <router-link v-for="t in trips" :key="t.id" :to="`/recorrido/${t.id}`" class="card rcard">
        <b>{{ t.name || `Recorrido ${t.id}` }}</b><span class="tag">{{ STATUS[t.status] }}</span>
        <div class="muted">Inicio {{ new Date(t.started_at).toLocaleString('es-CO') }}</div>
        <div v-if="t.status !== 'active'" class="muted">Duración {{ clockText(t.elapsed_s) }}</div>
        <div v-if="t.finished_at" class="muted">Fin {{ new Date(t.finished_at).toLocaleString('es-CO') }}</div>
      </router-link>
      <h2>Mis reportes</h2>
      <p v-if="loaded && !reports.length" class="muted">Aún no has publicado reportes.</p>
      <article v-for="report in reports" :key="report.id" class="card rcard">
        <b>{{ typeLabel(report.properties.type) }}</b>
        <span class="tag">{{ REPORT_STATE[report.properties.state] }}</span>
        <p>{{ report.properties.description }}</p>
        <form v-if="reportEdit === report.id" @submit.prevent="saveReport(report)">
          <label :for="'report-type-' + report.id">Tipo</label>
          <select :id="'report-type-' + report.id" v-model="reportDraft.type">
            <option v-for="item in TYPES" :key="item.v" :value="item.v">{{ item.l }}</option>
          </select>
          <label :for="'report-severity-' + report.id">Severidad</label>
          <select :id="'report-severity-' + report.id" v-model="reportDraft.severity">
            <option v-for="(label, key) in SEVERITY" :key="key" :value="key">{{ label }}</option>
          </select>
          <label :for="'report-description-' + report.id">Descripción</label>
          <textarea :id="'report-description-' + report.id" v-model.trim="reportDraft.description" rows="3" required />
          <div class="row">
            <button class="btn sm" :disabled="busy">Guardar reporte</button>
            <button class="btn ghost sm" type="button" :disabled="busy" @click="reportEdit = null">Cancelar</button>
          </div>
        </form>
        <div v-else-if="report.properties.state !== 'moderated'" class="row">
          <button class="btn ghost sm" :disabled="busy" @click="editReport(report)">Editar</button>
          <button class="btn ghost sm" :disabled="busy" @click="removeReport(report)">Borrar</button>
        </div>
      </article>
      <article class="card" style="margin-top:1rem">
        <h2 style="margin-top:0">Mis datos</h2>
        <p class="muted">Aceptaste el aviso de privacidad{{ me?.privacy_policy_version ? ` (versión ${me.privacy_policy_version})` : '' }}
          el {{ me?.privacy_consent_at ? new Date(me.privacy_consent_at).toLocaleDateString('es-CO') : '' }}.
          <RouterLink to="/privacidad" target="_blank">Leer el aviso</RouterLink></p>
        <p v-if="exportError" class="err" role="alert">{{ exportError }}</p>
        <button type="button" class="btn ghost sm" :disabled="busy" @click="downloadData">Descargar una copia de mis datos</button>
      </article>
      <button type="button" class="btn ghost" :disabled="busy" @click="logout">Cerrar sesión</button>
      <details v-if="me?.role === 'cyclist' && !me.is_superuser" class="card" style="margin-top:1rem">
        <summary>Eliminar mi cuenta</summary>
        <p>Se borrarán tus datos de cuenta, búsquedas y recorridos. Los incidentes que compartiste quedarán sin autor.</p>
        <form @submit.prevent="deleteAccount">
          <label for="delete-password">Confirma tu contraseña</label>
          <input id="delete-password" v-model="deletePassword" type="password" autocomplete="current-password" required />
          <p v-if="accountError" class="err" role="alert">{{ accountError }}</p>
          <button class="btn ghost sm" :disabled="busy">Eliminar definitivamente</button>
        </form>
      </details>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { api, errMsg, STATUS, KINDS, clockText, kmText } from '../lib/api'
import { TYPES, SEVERITY } from '../lib/map'

const FITNESS = { beginner: 'Principiante', intermediate: 'Intermedia', advanced: 'Avanzada' }
const ROLE = { cyclist: 'Ciclista', administrator: 'Administrador' }
const REPORT_STATE = { active: 'Activo', resolved: 'Resuelto', expired: 'Expirado', moderated: 'Retirado' }
const router = useRouter()
const favorites = ref([]), searches = ref([]), deletePassword = ref(''), accountError = ref(''), exportError = ref('')
const me = ref(null), trips = ref([]), reports = ref([]), err = ref(''), message = ref('')
const loaded = ref(false), busy = ref(false), editing = ref(false), profile = ref({})
const reportEdit = ref(null), reportDraft = ref({})
const typeLabel = (value) => TYPES.find((type) => type.v === value)?.l || value

async function loadReports() {
  reports.value = (await api.get('/reports/mine/')).data.features
}

function editProfile() {
  const { full_name, email, bicycle_type, fitness_level, route_preference } = me.value
  profile.value = { full_name, email, bicycle_type, fitness_level, route_preference, current_password: '' }
  editing.value = true
}

function editReport(report) {
  const { description, severity, type } = report.properties
  reportDraft.value = { description, severity, type }
  reportEdit.value = report.id
}

async function perform(action, success) {
  if (busy.value) return
  busy.value = true
  err.value = message.value = ''
  try {
    await action()
    message.value = success
  } catch (e) {
    err.value = errMsg(e)
  } finally {
    busy.value = false
  }
}

function saveProfile() {
  return perform(async () => {
    const { current_password, ...changes } = profile.value
    if (changes.email !== me.value.email) changes.current_password = current_password
    me.value = (await api.patch('/auth/me/', changes)).data
    profile.value = {}
    editing.value = false
  }, 'Perfil actualizado.')
}

function saveReport(report) {
  return perform(async () => {
    const { data } = await api.patch('/reports/' + report.id + '/', { type: 'Feature', properties: reportDraft.value })
    report.properties = data.properties
    reportEdit.value = null
    me.value = (await api.get('/auth/me/')).data
  }, 'Reporte actualizado.')
}

function removeReport(report) {
  if (!window.confirm('¿Borrar este reporte y sus votos?')) return
  return perform(async () => {
    await api.delete('/reports/' + report.id + '/')
    reports.value = reports.value.filter((item) => item.id !== report.id)
    me.value = (await api.get('/auth/me/')).data
  }, 'Reporte borrado.')
}

function logout() {
  return perform(async () => {
    await api.post('/auth/logout/')
    await router.replace('/login')
  }, '')
}

// Derecho de acceso (Ley 1581): descarga todo lo que la cuenta tiene guardado en un archivo JSON.
async function downloadData() {
  busy.value = true
  exportError.value = ''
  try {
    const { data } = await api.get('/auth/me/export/', { responseType: 'blob' })
    const link = document.createElement('a')
    link.href = URL.createObjectURL(data)
    link.download = 'bicisegura-mis-datos.json'
    link.click()
    setTimeout(() => URL.revokeObjectURL(link.href), 10000)
  } catch (e) {
    exportError.value = e.response?.status === 429 ? 'Ya descargaste tus datos varias veces. Inténtalo más tarde.' : errMsg(e)
  } finally {
    busy.value = false
  }
}

async function deleteAccount() {
  if (!window.confirm('¿Eliminar tu cuenta y todo tu historial?')) return
  busy.value = true
  accountError.value = ''
  try {
    await api.delete('/auth/me/', { data: { confirm: true, current_password: deletePassword.value } })
    await router.replace('/login')
  } catch (e) {
    accountError.value = errMsg(e)
  } finally {
    deletePassword.value = ''
    busy.value = false
  }
}

onMounted(async () => {
  try {
    const [m, t, history, saved] = await Promise.all([
      api.get('/auth/me/'), api.get('/trips/', { params: { recent: 1 } }), api.get('/routes/history/'), api.get('/routes/favorites/'), loadReports()
    ])
    favorites.value = saved.data
    searches.value = history.data.slice(0, 3)
    me.value = m.data
    trips.value = (t.data.results || t.data).slice(0, 3)
  } catch (e) {
    err.value = errMsg(e)
  } finally {
    loaded.value = true
  }
})
</script>

<style scoped>
.profile-stats{flex-wrap:wrap;margin-top:1rem}
article.rcard{cursor:default;overflow-wrap:anywhere}
</style>
