<template>
  <div class="page auth">
    <h1>{{ link ? 'Elige una contraseña nueva' : 'Recupera tu contraseña' }}</h1>
    <form v-if="!message" @submit.prevent="submit">
      <label v-if="link" for="new-password">Contraseña nueva</label>
      <input v-if="link" id="new-password" v-model="value" type="password" autocomplete="new-password" minlength="8" maxlength="128" required />
      <label v-else for="reset-email">Correo electrónico</label>
      <input v-if="!link" id="reset-email" v-model="value" type="email" autocomplete="email" required />
      <button class="btn" :disabled="busy">{{ busy ? 'Procesando…' : link ? 'Guardar contraseña' : 'Enviar enlace' }}</button>
    </form>
    <p v-if="message" role="status">{{ message }}</p>
    <p v-if="error" class="err" role="alert">{{ error }}</p>
    <RouterLink v-if="link && error" class="btn ghost" to="/recuperar">Pedir un nuevo enlace</RouterLink>
    <RouterLink to="/login" class="btn ghost">Volver a iniciar sesión</RouterLink>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { useRoute } from 'vue-router'
import { api, errMsg } from '../lib/api'

const route = useRoute()
const link = typeof route.query.uid === 'string' && typeof route.query.token === 'string'
const value = ref(''), error = ref(''), message = ref(''), busy = ref(false)

async function submit() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    const { data } = link
      ? await api.post('/auth/password/reset/confirm/', { uid: route.query.uid, token: route.query.token, password: value.value })
      : await api.post('/auth/password/reset/', { email: value.value })
    message.value = data.detail
  } catch (e) {
    error.value = errMsg(e)
  } finally {
    busy.value = false
  }
}
</script>
