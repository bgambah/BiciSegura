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
        <p>BiciSegura guarda tu nombre, correo y búsquedas para gestionar tu cuenta y mostrar tu historial privado. Las consultas de direcciones y rutas se envían a los proveedores cartográficos. Los incidentes se comparten sin mostrar el nombre de quien los reportó. Puedes descargar tus datos o eliminar tu cuenta desde Perfil.</p>
        <p><RouterLink to="/privacidad" target="_blank">Leer el aviso completo</RouterLink></p>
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
