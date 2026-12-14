<template>
  <div class="page auth policy">
    <h1>Aviso de privacidad</h1>
    <p class="muted">Versión {{ policy?.version || '…' }} · Ley 1581 de 2012 (protección de datos personales)</p>
    <p v-if="error" class="err" role="alert">{{ error }}</p>
    <template v-if="policy">
      <h2>Quién es el responsable</h2>
      <p>{{ policy.operator }}. Para consultas, reclamos o ejercer tus derechos escribe a
        <a :href="'mailto:' + policy.contact_email">{{ policy.contact_email }}</a>.</p>

      <h2>Qué datos tratamos y para qué</h2>
      <ul>
        <li><b>Cuenta:</b> nombre, correo y contraseña (guardada con un hash, nunca en claro) para identificarte y proteger tu sesión.
          Opcionalmente tipo de bicicleta, condición física y preferencia de ruta, para personalizar las sugerencias.</li>
        <li><b>Búsquedas y recorridos:</b> origen y destino, rutas calculadas, tiempos y si confirmaste tu llegada. Son privados: solo tú puedes verlos.
          Se conservan {{ policy.history_retention_days }} días y luego se borran automáticamente.</li>
        <li><b>Rutas favoritas:</b> las que tú marcas se conservan hasta que las quites o elimines tu cuenta.</li>
        <li><b>Reportes comunitarios:</b> tipo, gravedad, descripción y ubicación del incidente. Se publican <b>sin tu nombre ni tu correo</b>.
          Tus votos y denuncias no son visibles para otras personas.</li>
        <li><b>Seguridad:</b> intentos fallidos de inicio de sesión y la dirección IP, solo para limitar abusos y detectar ataques.</li>
        <li><b>Ubicación del dispositivo:</b> se lee en tu navegador solo cuando la autorizas. Se envía al servidor únicamente si la usas como origen,
          como lugar de un reporte o para recalcular una ruta durante un recorrido.</li>
      </ul>

      <h2>Servicios externos</h2>
      <p>Para funcionar, BiciSegura consulta terceros y les envía lo mínimo necesario:</p>
      <ul>
        <li>OpenStreetMap: tu navegador pide las imágenes del mapa (el proveedor ve tu dirección IP).</li>
        <li>OSRM y Valhalla (FOSSGIS): puntos de origen y destino para calcular rutas en bicicleta; Valhalla solo cuando activas filtros de vía.</li>
        <li>Brevo o Gmail (según el despliegue): tu correo y el enlace de recuperación, solo si pides recuperar tu contraseña.</li>
        <li>Photon (Komoot) y Catastro de Bogotá: el texto de la dirección que escribes.</li>
        <li>Open-Meteo (Copernicus): coordenadas del trazado para estimar las pendientes.</li>
      </ul>
      <p>Cada proveedor tiene sus propias políticas. No vendemos ni cedemos tus datos a nadie más.</p>

      <h2>Tus derechos</h2>
      <p>Puedes conocer, actualizar y rectificar tus datos, pedir prueba de la autorización, revocarla y solicitar la supresión de tus datos.
        Desde <b>Perfil</b> puedes editar tus datos, <b>descargar una copia</b> de todo lo que guardamos sobre ti y <b>eliminar tu cuenta</b>.
        Si consideras que no se respetaron tus derechos, puedes presentar una queja ante la Superintendencia de Industria y Comercio.</p>

      <h2>Cuánto tiempo guardamos los datos</h2>
      <p>Mientras tu cuenta esté activa. Al eliminarla borramos tu cuenta, búsquedas y recorridos; los incidentes que compartiste quedan sin autor.
        La aplicación no garantiza actualmente la generación y conservación de copias de seguridad diarias en el entorno de producción.
        Por ello, no podemos afirmar un plazo de eliminación de los datos a partir de copias de seguridad.</p>

      <h2>Cómo protegemos tus datos</h2>
      <p>Comunicación cifrada (HTTPS), contraseñas con hash, sesiones con vencimiento, límites ante intentos repetidos y acceso restringido por rol.</p>
    </template>
    <RouterLink to="/login" class="btn ghost">Volver</RouterLink>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import axios from 'axios'
import { API } from '../lib/map'
import { errMsg } from '../lib/api'

const policy = ref(null), error = ref('')
onMounted(async () => {
  try {
    policy.value = (await axios.get(`${API}/privacy/`)).data
  } catch (e) {
    error.value = errMsg(e)
  }
})
</script>

<style scoped>
.policy{max-width:760px}
.policy h2{margin-top:1.4rem}
.policy ul{padding-left:1.1rem;line-height:1.5}
.policy li{margin:.35rem 0}
</style>
