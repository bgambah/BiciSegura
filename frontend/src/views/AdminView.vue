<template>
  <div class="page">
    <h1>Administración</h1>
    <p v-if="error" class="err" role="alert">{{ error }}</p>
    <p v-if="notice" role="status">{{ notice }}</p>

    <p v-if="!stats && !error" role="status">Cargando estadísticas…</p>
    <template v-if="stats">
      <div class="seg" aria-label="Secciones de administración">
        <button v-for="(label, key) in SECTIONS" :key="key" :class="{ on: section === key }"
                :disabled="busy" @click="switchSection(key)">{{ label }}</button>
      </div>

      <section v-if="section === 'stats'">
        <div class="stat-grid">
          <div v-for="(label, key) in METRICS" :key="key" class="card metric">
            <strong>{{ stats[key] }}</strong><span class="muted">{{ label }}</span>
          </div>
        </div>
        <h2>Reportes por tipo</h2>
        <p v-if="!stats.reports_by_type.length" class="muted">Aún no hay reportes.</p>
        <div v-else class="card">
          <div v-for="type in stats.reports_by_type" :key="type.type" class="row admin-between">
            <span>{{ typeLabel(type.type) }}</span><strong>{{ type.total }}</strong>
          </div>
        </div>
        <h2>Rutas elegidas</h2>
        <p v-if="!stats.route_choices.length" class="muted">Aún no hay recorridos registrados.</p>
        <div v-else class="card">
          <div v-for="item in stats.route_choices" :key="item.kind" class="row admin-between">
            <span>{{ KINDS[item.kind] || 'Alternativa' }}</span><strong>{{ item.total }}</strong>
          </div>
        </div>
        <h2>Efectividad del enrutamiento</h2>
        <p v-if="stats.routing_effectiveness.arrival_pct == null" class="muted">Todavía no hay recorridos con llegada registrada.</p>
        <div v-else class="card">
          <p>{{ stats.routing_effectiveness.arrival_pct }} % llegó al destino ({{ stats.routing_effectiveness.arrivals }} de {{ stats.routing_effectiveness.tracked_trips }} recorridos cerrados).</p>
          <p v-if="stats.routing_effectiveness.mean_time_error_s != null">
            Diferencia media entre tiempo estimado y real en las llegadas: {{ clockText(stats.routing_effectiveness.mean_time_error_s) }}.
          </p>
        </div>
        <h2>Zonas con más accidentes reportados</h2>
        <p v-if="!stats.hotspots.length" class="muted">Aún no hay concentraciones registradas.</p>
        <div v-else class="card">
          <div v-for="spot in stats.hotspots" :key="spot.lat + ',' + spot.lng" class="row admin-between">
            <RouterLink :to="{path:'/incidentes', query:{lat:spot.lat, lng:spot.lng, type:'accident'}}">{{ spot.lat }}, {{ spot.lng }}</RouterLink>
            <strong>{{ spot.total }} accidentes</strong>
          </div>
        </div>
      </section>

      <section v-else-if="section === 'reports'">
        <label for="moderation-scope">Mostrar reportes</label>
        <select id="moderation-scope" v-model="scope" :disabled="busy" @change="loadRows(1)">
          <option value="pending">Con denuncias pendientes</option>
          <option value="all">Todos los reportes</option>
        </select>
        <p v-if="!loading && !rows.length" class="muted">No hay reportes en esta vista.</p>
        <article v-for="report in rows" :key="report.id" class="card admin-entry">
          <b>{{ typeLabel(report.type) }}</b>
          <span class="tag">{{ REPORT_STATES[report.state] }}</span>
          <p>{{ report.description }}</p>
          <p class="muted">{{ report.author_name || 'Autor anónimo' }} · {{ SEVERITY[report.severity] }}</p>
          <details v-if="report.flags.length">
            <summary>{{ report.flags.length }} denuncias</summary>
            <ul>
              <li v-for="flag in report.flags" :key="flag.id">
                {{ flag.reporter_name }}: {{ flag.reason }} <span class="muted">({{ flag.reviewed_at ? 'revisada' : 'pendiente' }})</span>
              </li>
            </ul>
          </details>
          <form v-if="editing === report.id" @submit.prevent="review(report, 'edit')">
            <label :for="'mod-description-' + report.id">Descripción</label>
            <textarea :id="'mod-description-' + report.id" v-model="draft.description" rows="2" required />
            <label :for="'mod-type-' + report.id">Tipo</label>
            <select :id="'mod-type-' + report.id" v-model="draft.type">
              <option v-for="type in TYPES" :key="type.v" :value="type.v">{{ type.l }}</option>
            </select>
            <label :for="'mod-severity-' + report.id">Severidad</label>
            <select :id="'mod-severity-' + report.id" v-model="draft.severity">
              <option v-for="(label, key) in SEVERITY" :key="key" :value="key">{{ label }}</option>
            </select>
            <div class="row">
              <button class="btn sm" :disabled="busy">Guardar revisión</button>
              <button type="button" class="btn ghost sm" @click="editing = null">Cancelar</button>
            </div>
          </form>
          <div v-else class="row">
            <button class="btn ghost sm" :disabled="busy" @click="review(report, 'validate')">
              {{ report.state === 'moderated' ? 'Restaurar' : 'Validar' }}
            </button>
            <button class="btn ghost sm" :disabled="busy" @click="editReport(report)">Editar</button>
            <button v-if="report.state !== 'moderated'" class="btn ghost sm" :disabled="busy"
                    @click="review(report, 'remove')">Retirar del mapa</button>
          </div>
        </article>
      </section>

      <section v-else>
        <form @submit.prevent="loadRows(1)">
          <label for="find-users">Buscar por nombre o correo</label>
          <div class="row">
            <input id="find-users" v-model="query" maxlength="100" />
            <select v-model="userStatus" aria-label="Estado de la cuenta">
              <option value="">Todos los estados</option>
              <option v-for="(label, key) in USER_STATES" :key="key" :value="key">{{ label }}</option>
            </select>
            <button class="btn ghost sm" :disabled="busy">Buscar</button>
          </div>
        </form>
        <p v-if="!loading && !rows.length" class="muted">No hay cuentas que coincidan con la búsqueda.</p>
        <article v-for="user in rows" :key="user.id" class="card admin-entry">
          <b>{{ user.full_name }}</b><span class="tag">{{ USER_STATES[user.status] }}</span>
          <p class="muted">{{ user.email }}</p>
          <div v-if="user.role === 'cyclist' && !user.protected" class="row">
            <button v-if="user.status === 'suspended'" class="btn ghost sm" :disabled="busy" @click="updateUser(user, 'active')">Activar</button>
            <button v-if="user.status === 'active'" class="btn ghost sm" :disabled="busy" @click="updateUser(user, 'suspended')">Suspender</button>
            <button v-if="user.status !== 'terminated'" class="btn ghost sm" :disabled="busy" @click="updateUser(user, 'terminated')">Dar de baja</button>
          </div>
        </article>
      </section>

      <p v-if="loading" role="status">Cargando…</p>
      <nav v-if="previous || next" class="row" aria-label="Páginas de resultados">
        <button class="btn ghost sm" :disabled="!previous || loading || busy" @click="loadRows(page - 1)">Anterior</button>
        <span>Página {{ page }}</span>
        <button class="btn ghost sm" :disabled="!next || loading || busy" @click="loadRows(page + 1)">Siguiente</button>
      </nav>
    </template>
  </div>
</template>

<script setup>
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { api, errMsg, KINDS, clockText } from '../lib/api'
import { TYPES, SEVERITY } from '../lib/map'

const SECTIONS = { stats: 'Estadísticas', reports: 'Moderación', users: 'Cuentas' }
const METRICS = { users: 'Cuentas', active_users: 'Cuentas habilitadas',
  recent_active_users: 'Usuarios activos en los últimos 30 días', reports: 'Reportes',
  pending_reports: 'Reportes por revisar', finished_trips: 'Recorridos finalizados', bikeways: 'Tramos de ciclorruta' }
const REPORT_STATES = { active: 'Activo', resolved: 'Resuelto', expired: 'Expirado', moderated: 'Retirado' }
const USER_STATES = { active: 'Activa', suspended: 'Suspendida', terminated: 'Dada de baja' }
const stats = ref(null), error = ref(''), notice = ref(''), section = ref('stats')
const scope = ref('pending'), userStatus = ref(''), query = ref(''), rows = ref([]), page = ref(1)
const previous = ref(false), next = ref(false), editing = ref(null), draft = ref({})
const busy = ref(false), loading = ref(false)
let pending
const typeLabel = (type) => TYPES.find((item) => item.v === type)?.l || type

async function loadStats() {
  stats.value = (await api.get('/management/stats/')).data
}

async function loadRows(number) {
  pending?.abort()
  const request = new AbortController()
  pending = request
  loading.value = true
  error.value = ''
  try {
    const { data } = await api.get('/management/' + section.value + '/', {
      params: { page: number, scope: scope.value, q: query.value, status: userStatus.value }, signal: request.signal
    })
    if (request.signal.aborted) return
    page.value = number
    rows.value = data.results
    previous.value = !!data.previous
    next.value = !!data.next
  } catch (e) {
    if (!request.signal.aborted) error.value = errMsg(e)
  } finally {
    if (!request.signal.aborted) loading.value = false
  }
}

function switchSection(key) {
  pending?.abort()
  section.value = key
  rows.value = []
  previous.value = next.value = loading.value = false
  editing.value = null
  error.value = notice.value = ''
  if (key !== 'stats') loadRows(1)
  else loadStats().catch((e) => { error.value = errMsg(e) })
}

function editReport(report) {
  const { type, severity, description } = report
  draft.value = { type, severity, description }
  editing.value = report.id
}

async function act(send, message) {
  busy.value = true
  error.value = notice.value = ''
  try {
    await send()
    editing.value = null
    notice.value = message
    const mayRemoveRow = (section.value === 'reports' && scope.value === 'pending') ||
      (section.value === 'users' && userStatus.value)
    const fallbackPage = mayRemoveRow && rows.value.length === 1 ? Math.max(1, page.value - 1) : page.value
    await Promise.all([loadStats(), loadRows(fallbackPage)])
  } catch (e) {
    error.value = errMsg(e)
  } finally {
    busy.value = false
  }
}

function review(report, decision) {
  if (decision === 'remove' && !window.confirm('¿Retirar este reporte del mapa?')) return
  return act(() => api.post('/management/reports/' + report.id + '/review/', {
    decision, ...(decision === 'edit' ? draft.value : {})
  }), 'Revisión guardada.')
}

function updateUser(user, status) {
  if (status !== 'active' && !window.confirm('¿Cambiar el estado de acceso de esta cuenta?')) return
  return act(() => api.patch('/management/users/' + user.id + '/', { status }), 'Cuenta actualizada.')
}

onMounted(async () => {
  try { await loadStats() }
  catch (e) { error.value = e.response?.status === 403 ? 'Esta sección es exclusiva para administradores.' : errMsg(e) }
})
onBeforeUnmount(() => pending?.abort())
</script>

<style scoped>
.stat-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:.7rem}
.metric{display:grid;gap:.2rem}
.metric strong{font-size:1.6rem}
.admin-between{justify-content:space-between}
.admin-entry{margin:.6rem 0;overflow-wrap:anywhere}
.admin-entry details{margin-bottom:.4rem}
.admin-entry ul{padding-left:1.3rem}
</style>
