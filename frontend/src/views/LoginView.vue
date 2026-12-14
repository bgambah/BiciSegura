<template>
  <div class="page auth">
    <h1>¡Qué bueno verte de nuevo!</h1>
    <p class="muted">Tu ciudad. Tu bici. Tu ruta segura.</p>
    <div class="seg">
      <button :class="{ on: !reg }" @click="reg = false">Iniciar sesión</button>
      <button :class="{ on: reg }" @click="reg = true">Registrarse</button>
    </div>
    <form @submit.prevent="send">
      <template v-if="reg"><label>Nombre completo</label><input v-model="f.full_name" required /></template>
      <label>Correo electrónico</label><input v-model="f.email" type="email" placeholder="nombre@correo.com" required />
      <label>Contraseña</label><input v-model="f.password" type="password" minlength="8" required />
      <details v-if="reg">
        <summary>Aviso de privacidad</summary>
        <p style="text-align:justify">BiciSegura trata tu nombre, correo, búsquedas, recorridos y reportes para gestionar tu cuenta, calcular rutas y alertarte sobre incidentes. Las direcciones y coordenadas se envían a proveedores cartográficos. Los demás ciclistas ven tus reportes sin tu nombre; la administración sí puede verlo para moderar. Puedes conocer, corregir y suprimir tus datos, y eliminar tu cuenta desde Perfil.</p>
        <p><a href="/privacidad.html" target="_blank" rel="noopener" style="color:var(--acc)">Leer la política completa</a></p>
      </details>
      <label v-if="reg" class="row"><input v-model="f.privacy_accepted" style="width:auto" type="checkbox" required /> Acepto el aviso de privacidad</label>
      <p v-if="err" class="err">{{ err }}</p>
      <button class="btn" :disabled="busy">{{ reg ? 'Crear cuenta' : 'Iniciar sesión' }}</button>
    </form>
    <RouterLink v-if="!reg" to="/recuperar" class="btn ghost">Olvidé mi contraseña</RouterLink>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import axios from 'axios'
import { useRouter } from 'vue-router'
import { API } from '../lib/map'
import { errMsg } from '../lib/api'

const router = useRouter()
const reg = ref(false)
const err = ref(''), busy = ref(false)
const f = ref({ full_name: '', email: '', password: '', privacy_accepted: false })

async function send() {
  busy.value = true
  err.value = ''
  try {
    if (reg.value) await axios.post(`${API}/auth/register/`, f.value)
    const { data } = await axios.post(`${API}/auth/login/`, { email: f.value.email, password: f.value.password })
    localStorage.setItem('token', data.access)
    localStorage.setItem('refreshToken', data.refresh)
    router.push('/')
  } catch (e) {
    err.value = errMsg(e)
  } finally {
    busy.value = false
  }
}
</script>
