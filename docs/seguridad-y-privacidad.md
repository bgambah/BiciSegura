# Seguridad, privacidad y pendientes (paquete mínimo)

Cambios sobre `f-completas`, pensados para la app que ya está desplegada en Render. No incluyen el modo Docker con HTTPS, la instalación como app ni la herramienta de carga (están aparte, en el paquete completo).

## Qué cambia

- **Seguridad:** la app se niega a arrancar fuera de localhost con las claves de desarrollo (`bicisegura_api/security.py`); límites de intentos por persona real (`core/middleware.py`, `CLIENT_IP_HEADER`); límites nuevos en registro (10/h por IP), cálculo de rutas (30/min) y descarga de datos (5/h); cabeceras de seguridad del frontend (`core/security_headers.py`); registro de intentos fallidos (`bicisegura.security`).
- **Privacidad (RNF-09):** aviso completo en `/privacidad`, versión y fecha del consentimiento, descarga de los propios datos desde Perfil, y borrado automático del historial de más de 365 días (las rutas favoritas se conservan).
- **Pendientes (RF-13):** el tiempo de cada ruta suma el costo de los tramos con pendiente mayor al 5 % (cotas de Open-Meteo) y la comparación muestra "↑ N m de subida". Si el servicio de cotas falla, la ruta sale igual.
- **Migraciones 0014 y 0015:** solo agregan dos columnas; son seguras sobre la base existente.

## Variables de entorno (Render → Environment)

| Variable | Valor | Para qué |
|---|---|---|
| `CLIENT_IP_HEADER` | `HTTP_CF_CONNECTING_IP` | IP real de cada persona (ya está en `render.yaml`; en un servicio existente se agrega a mano). |
| `PRIVACY_OPERATOR_NAME` | nombre del responsable | Lo que muestra el aviso de privacidad. |
| `PRIVACY_CONTACT_EMAIL` | correo de contacto | Ídem. |
| `HISTORY_RETENTION_DAYS` | `365` (opcional) | Días que se conserva el historial. |
| `ELEVATION_API_URL` | vacío (opcional) | Vacío desactiva el ajuste por pendiente. |
| `CACHE_BACKEND` | `db` (opcional) | Solo si algún día hay más de un proceso (requiere `createcachetable`). |

## Comprobar después de desplegar

1. `/api/health/` responde y la app abre.
2. Registro e inicio de sesión funcionan; Perfil muestra "Mis datos" y descarga un JSON propio.
3. `/privacidad` muestra el aviso con el responsable que configuraste.
4. Haz dos inicios de sesión fallidos desde redes distintas y mira los registros: las líneas `login_failed ... ip=` deben mostrar **una IP distinta por red**. Si todas salen iguales, quita `CLIENT_IP_HEADER` y define `NUM_PROXIES` (1, 2 o 3).
5. En "Elige tu ruta", un trayecto con cuestas muestra "↑ N m" y un tiempo mayor.
6. Con F12 → Consola abierta, usa mapa, rutas y reportes: no deben aparecer errores de "Content Security Policy".

## Pruebas

`python manage.py test core.tests core.tests_requirements` (76 pruebas).
