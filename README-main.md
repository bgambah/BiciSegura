# BiciSegura · Guía de la rama `main`

BiciSegura es un prototipo web para ciclistas de Bogotá. Permite consultar incidentes reportados por la comunidad, comparar trazados entre dos puntos y llevar el registro de un recorrido. El mapa también puede mostrar zonas con concentración de incidentes y ciclorrutas importadas.

Esta guía describe el [commit `9030f7d` publicado en `main`][snapshot]. En esa versión se pueden probar los flujos de búsqueda, comparación, reporte y recorrido. El planificador dibuja una recta y dos trazados en L. Para navegar por calles y ciclorrutas haría falta un motor que conozca la red vial.

## Índice

- [Qué puede hacer cada persona](#qué-puede-hacer-cada-persona)
- [Cómo ejecutar esta versión](#cómo-ejecutar-esta-versión)
- [Arquitectura y mapa del código](#arquitectura-y-mapa-del-código)
- [Qué ocurre en cada flujo](#qué-ocurre-en-cada-flujo)
- [Datos que guarda el sistema](#datos-que-guarda-el-sistema)
- [Referencia de la API](#referencia-de-la-api)
- [Alcance y pendientes](#alcance-y-pendientes)
- [Orden sugerido para leer el código](#orden-sugerido-para-leer-el-código)

## Qué puede hacer cada persona

| Persona | Qué encuentra en esta versión |
| --- | --- |
| Visitante | Puede entrar con el botón de invitado, probar el planificador, ver el mapa, crear un reporte anónimo e iniciar un recorrido de prueba. |
| Ciclista con cuenta | También puede votar en reportes y consultar su perfil e historial. Los reportes y recorridos que crea quedan asociados a su cuenta. |
| Personal administrador | Accede al panel técnico de Django en `/admin/` con una cuenta habilitada. Desde allí puede consultar y gestionar los modelos registrados. La aplicación Vue mantiene el mismo menú para ciclistas y administradores. |

Un primer recorrido por la aplicación consiste en crear una cuenta en **Iniciar sesión**, elegir dos puntos en **Rutas**, comparar las opciones, iniciar una y luego pausarla o finalizarla. Para probar la otra función central, publica un incidente desde **Reportar** y localízalo en **Incidentes**. El menú **Perfil** reúne los datos de cuenta y el historial.

## Cómo ejecutar esta versión

Necesitas Git, Docker con Compose, Python 3.12 o posterior y Node.js con npm. Para el frontend, Node 22.18 o posterior dentro de la serie 22 cumple los rangos declarados en el lockfile. GeoDjango necesita GDAL, GEOS y PROJ en la máquina que ejecuta Django. En Windows se pueden instalar con OSGeo4W. El contenedor de esta versión levanta PostgreSQL con PostGIS. Django y Vite se ejecutan por separado en la máquina local.

### 1. Obtener la versión documentada e iniciar la base de datos

Usa una carpeta nueva para probarla, en especial si ya tienes una copia de BiciSegura con cambios propios.

```powershell
git clone --branch main --single-branch https://github.com/bgambah/BiciSegura.git BiciSegura-main
cd BiciSegura-main
git switch --detach 9030f7db2b01a26a724e1dbf49bfe9779519179a
docker compose up -d db
docker compose ps
```

El [archivo de Compose][compose] usa `postgis/postgis:15-3.4`. Publica el puerto interno `5432` en el `5433` del equipo y conserva los datos en el volumen `postgis_data`. Si ya hay un contenedor llamado `bicisegura_db`, verifica de qué proyecto es y qué datos contiene antes de reutilizarlo.

### 2. Iniciar el backend

En una terminal de PowerShell, desde la raíz de la copia, ejecuta estos comandos. Usa como `OSGEO4W_ROOT` la ruta de tu instalación, que debe contener `bin` y `share`.

```powershell
cd backend
python -m venv venv
.\venv\Scripts\python.exe -m pip install django djangorestframework djangorestframework-gis psycopg2-binary django-cors-headers djangorestframework-simplejwt
$env:OSGEO4W_ROOT = 'C:\OSGeo4W'
.\venv\Scripts\python.exe manage.py migrate
.\venv\Scripts\python.exe manage.py runserver
```

En Windows, [`settings.py`][settings] busca `gdal313.dll` y `geos_c.dll` dentro de `bin`. Si la DLL de GDAL instalada tiene otro nombre, ajusta `GDAL_LIBRARY_PATH` en tu copia de prueba. En Linux o macOS instala las bibliotecas espaciales con el gestor del sistema y usa el intérprete del entorno virtual correspondiente. Las migraciones ya están incluidas. La rama enumera las dependencias Python en el README. El entorno se instala sin versiones fijadas.

| Configuración del backend | Valor local |
| --- | --- |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD` | `bicisegura_db`, `postgres`, `bici_admin` |
| `DB_HOST`, `DB_PORT` | `localhost`, `5433` |
| `DJANGO_DEBUG` | `True` |
| `DJANGO_ALLOWED_HOSTS` | Lista separada por comas. Vacía por defecto con la configuración de desarrollo. |
| `DJANGO_SECRET_KEY` | Tiene un valor de desarrollo. Se puede sobrescribir con una variable de entorno. |
| Orígenes permitidos por CORS | `http://localhost:5173` y `http://127.0.0.1:5173` |

Para crear una cuenta de administración, ejecuta `.\venv\Scripts\python.exe manage.py createsuperuser` desde `backend/`. Después abre [el panel local de Django](http://127.0.0.1:8000/admin/). Puedes verificar que la API responde abriendo [la lista de reportes](http://127.0.0.1:8000/api/reports/), que estará vacía en una instalación nueva.

### 3. Iniciar el frontend

En otra terminal, desde la raíz de la copia, inicia Vite con estos comandos.

```powershell
cd frontend
npm ci
npm run dev
```

Abre [la aplicación local](http://localhost:5173/). La URL de la API está fijada en [`frontend/src/lib/map.js`][map] como `http://127.0.0.1:8000/api`. Si Vite escoge otro puerto porque el 5173 está ocupado, libera el puerto o ajusta la lista CORS en tu copia. `npm run build` genera la versión estática del frontend en `frontend/dist/`.

### 4. Cargar ciclorrutas para probar la capa

El repositorio trae el importador, pero la capa empieza vacía. Consigue un GeoJSON con tramos de ciclorruta, por ejemplo una exportación del catálogo de datos abiertos de Bogotá. Desde `backend/` ejecuta:

```powershell
.\venv\Scripts\python.exe manage.py load_bikeways "C:\datos\ciclorrutas.geojson"
```

El [importador][loader] acepta `Feature` y `FeatureCollection` con geometrías `LineString` o `MultiLineString`. Divide las multilíneas en tramos, conserva un nombre cuando encuentra un campo reconocido y descarta la coordenada vertical. Supone EPSG:4326. Si el archivo usa otro sistema, pasa `--srid` con su código EPSG para transformarlo durante la carga. Una segunda importación añade filas. Usa `--clear` solo cuando quieras sustituir todas las ciclorrutas existentes. Comprueba el resultado en **Incidentes → Ciclorrutas** o en `GET /api/bikeways/`.

## Arquitectura y mapa del código

El navegador ejecuta una aplicación de página única en Vue. Django REST Framework recibe las operaciones de la interfaz. GeoDjango proporciona los campos espaciales y las consultas que PostgreSQL ejecuta con PostGIS. El navegador solicita por separado las teselas del mapa y, cuando alguien busca por texto, las coordenadas de la dirección.

```mermaid
flowchart LR
    UI["Vue · navegador"] -->|"REST · JSON y GeoJSON"| API["Django REST Framework"]
    API -->|"ORM · GeoDjango"| DB["PostgreSQL · PostGIS"]
    UI -->|"Dirección a coordenadas"| GEO["Nominatim"]
    UI -->|"Teselas del mapa"| OSM["OpenStreetMap"]
```

| Archivo o carpeta | Para qué sirve |
| --- | --- |
| [`backend/manage.py`][manage] | Entrada para arrancar Django, aplicar migraciones, crear administradores y ejecutar el importador. |
| [`backend/bicisegura_api/`][project] | Configuración de Django, conexión a la base de datos, prefijos globales `/api/` y `/admin/`, y puntos de entrada WSGI y ASGI. |
| [`core/urls.py`][urls] y [`core/views.py`][views] | Relacionan las URLs con clases de DRF. Las vistas definen permisos, consultas y operaciones como votar, buscar rutas o cambiar el estado de un recorrido. |
| [`core/serializers.py`][serializers] | Valida los datos que llegan y convierte los modelos en JSON o GeoJSON. Define campos de solo lectura y calcula datos de salida como `elapsed_s` y `vote_wait_s`. |
| [`core/services.py`][services] | Contiene la geometría aproximada, los trazados de prueba, la estimación de distancias y tiempos, el índice de seguridad y las zonas inseguras. |
| [`core/models.py`][models] y [`core/migrations/`][migrations] | Declaran las entidades, relaciones y restricciones. Las migraciones versionan los cambios del esquema. |
| [`core/admin.py`][admin] y [`load_bikeways.py`][loader] | Registran los modelos en Django Admin e importan la capa de ciclorrutas desde la terminal, respectivamente. |
| [`frontend/src/main.js`][frontend-main], [`App.vue`][app] y [`router/`][router] | Montan Vue, instalan Vue Router y Pinia, muestran el menú y controlan el acceso a pantallas. Las vistas mantienen su estado con Vue y no hay stores de Pinia en esta versión. |
| [`frontend/src/lib/api.js`][api] y [`lib/map.js`][map] | Centralizan el cliente HTTP, el envío del JWT, el manejo básico de errores, los formatos visibles, la creación del mapa y los íconos. |
| [`frontend/src/views/`][screens] | Contiene una vista Vue por pantalla. Cada vista coordina los formularios, llamadas a la API y capas de mapa que necesita. |
| [`frontend/index.html`][index], [`public/`][public] y [`src/style.css`][style] | Página HTML base y título, logo y favicon, y estilos compartidos. Los marcadores SVG específicos están en [`src/assets/markers/`][markers]. |
| [`frontend/package.json`][package], [`vite.config.js`][vite] y `package-lock.json` | Dependencias, scripts, configuración de Vite y árbol de dependencias utilizado por `npm ci`. |
| [`docs/`][docs] | Documentación de diseño de los talleres [1][workshop-1], [2][workshop-2], [2, parte 1][workshop-2a] y [2, parte 2][workshop-2b]. Para confirmar qué quedó implementado en este commit, revisa las vistas, los modelos y las URLs. |

### Patrones y decisiones de diseño

- **Arquitectura por capas.** Vue se ocupa de la presentación, las vistas DRF coordinan las peticiones, `services.py` concentra el cálculo geográfico y el ORM accede a la base de datos. Parte de la lógica de recorridos y votos vive en `views.py`.
- **Interfaz de datos mediante serializadores.** Los serializadores definen el contrato HTTP y adaptan geometrías del ORM al formato GeoJSON que puede dibujar Leaflet. Por ejemplo, un reporte guarda un `PointField` y viaja como un `Feature` con `geometry` y `properties`.
- **Command en la importación.** `load_bikeways` implementa un comando de gestión de Django. El framework reconoce el comando, interpreta sus argumentos y llama a `handle()`. La sustitución y la inserción de tramos quedan dentro de una transacción.

## Qué ocurre en cada flujo

### Pantallas y entrada al sistema

| URL de la aplicación | Archivo en `frontend/src/views/` | Función |
| --- | --- | --- |
| `/login` | `LoginView.vue` | Registro, inicio de sesión por correo y contraseña, y acceso temporal de invitado. |
| `/` | `RutasView.vue` | Captura origen, destino y preferencia. Admite texto, clic en el mapa y GPS para el origen. |
| `/elegir` | `ElegirRutaView.vue` | Recibe los IDs por URL, pide el detalle de las alternativas en paralelo, las dibuja y permite iniciar una. |
| `/recorrido/:id` | `RecorridoView.vue` | Carga el recorrido y su trazado. Muestra el cronómetro, la posición y los incidentes cercanos. Permite cambiar el estado y el nombre. |
| `/incidentes` | `IncidentesView.vue` | Alterna entre reportes, zonas inseguras y ciclorrutas. Muestra detalles, filtros por tipo y fecha, y los botones de voto. |
| `/reportar` | `ReportarView.vue` | Captura tipo, severidad, descripción y ubicación, elegida con el mapa o el GPS. |
| `/perfil` | `PerfilView.vue` | Muestra los datos de la cuenta, los conteos y el historial propio. Desde allí se puede reabrir un recorrido para consultarlo. |

El registro usa el gestor del modelo `User` para guardar el hash de la contraseña. El login devuelve un JWT de acceso de 30 minutos y un token de renovación de un día. Vue guarda el de acceso en `localStorage` y Axios lo envía como `Authorization: Bearer <token>`. El acceso invitado usa una marca local. Cuando el backend devuelve `401` para una sesión con token, el cliente redirige a `/login` y el router limpia ambas claves. La API tiene una operación de renovación que esta interfaz todavía no usa.

### De una dirección a una alternativa

1. Si el usuario escribe direcciones, al pulsar **Buscar rutas** el navegador consulta Nominatim para cada campo que todavía necesita coordenadas, primero el origen y luego el destino. Pide un resultado dentro de un rectángulo de Bogotá. Los puntos ya elegidos en el mapa o por GPS evitan esa consulta. La búsqueda no ofrece autocompletado y puede omitir direcciones que Nominatim no reconoce.
2. La interfaz envía dos objetos `{lat, lng}` y una preferencia a `POST /api/routes/search/`. Django valida los rangos de coordenadas y convierte el orden para GeoDjango.
3. `candidate_paths()` genera una recta y dos alternativas de dos segmentos. Con puntos alineados los trazados pueden coincidir. El servicio selecciona los incidentes activos y las líneas de ciclorruta del área de búsqueda. Estima la longitud con una proyección local aproximada y el tiempo con una velocidad fija de **15 km/h**.
4. El servicio asigna **Más rápida** a la menor distancia. De las dos restantes, asigna **Más ciclorrutas** a la de mayor cobertura y **Más segura** a la otra. Si empatan en cobertura, escoge **Más segura** por índice. Así, las etiquetas identifican los resultados de esa regla de reparto. La etiqueta de seguridad no garantiza que sea el valor máximo entre los tres trazados.
5. Django guarda las tres opciones como filas de `Route` y devuelve primero la que corresponde a la preferencia. **Elige tu ruta** carga los detalles y dibuja cada línea. Al iniciar una opción se crea un `Trip` asociado a esa ruta.

| Métrica | Cálculo en `services.py` |
| --- | --- |
| Índice de seguridad de la ruta | Parte de 100. Cada incidente activo a 100 m o menos del trazado resta `8 × factor de severidad × current_weight`. Los factores para baja, media y alta son 1, 2 y 3. Se redondea y se aplica un mínimo de 0. |
| Porcentaje de ciclorruta | Toma muestras del trazado cada 50 m aproximadamente y calcula qué porcentaje queda a 30 m o menos de una línea importada. Un valor de 0 también puede indicar que la capa está vacía. |
| Zonas inseguras | Agrupa los incidentes activos en celdas de 0,005° de lado, aproximadamente 550 m en Bogotá. A cada celda le resta `10 × suma de los pesos efectivos` desde 100. Devuelve los polígonos cuyo índice queda por debajo del umbral, normalmente 60. |

La puntuación refleja los reportes activos disponibles y su cercanía. Las zonas sin reportes quedan fuera de la capa de zonas inseguras, incluso si hay poca información de la comunidad en ese sector.

### De un reporte a una alerta

Al guardar un incidente, el navegador envía una ubicación puntual y los datos del formulario. El mapa solicita reportes activos y dibuja marcadores por tipo. La consulta de ciclorrutas usa el rectángulo visible del mapa y vuelve a pedir datos al terminar un desplazamiento. La capa de zonas se obtiene como polígonos calculados por el backend.

Un ciclista con sesión tiene un voto vigente por reporte. **Sigue ocurriendo** y **Ya se solucionó** son opciones del mismo voto. Pasada una hora puede cambiarlo. Django bloquea la fila del reporte dentro de una transacción, actualiza los contadores y lo marca resuelto al alcanzar tres votos vigentes de solución de usuarios distintos. Resuelto, deja de aparecer en las consultas normales y de afectar el índice. Confirmar un reporte cambia el contador, pero el endpoint de voto no recalcula `current_weight`.

Durante un recorrido en marcha, el navegador usa el GPS para consultar incidentes activos en un radio de **300 m**. Las actualizaciones por posición limitan la frecuencia de consulta a alrededor de 15 segundos. La vista coloca los marcadores en el mapa y lista hasta cinco incidentes cercanos. Si no obtiene GPS al iniciar, usa el origen como referencia. Las alertas son visuales.

### Cronómetro e historial

Al iniciar, el servidor anota la hora desde la cual corre el tramo activo. Al pausarlo o finalizarlo acumula los segundos de ese tramo. Al reanudarlo empieza a contar desde una nueva marca. El campo calculado `elapsed_s` es la fuente del tiempo efectivo y la interfaz hace avanzar el reloj entre respuestas. Renombrar un recorrido solo cambia su nombre. El historial consulta recorridos del usuario con sesión, ordenados del más reciente al más antiguo. Guarda la ruta elegida y el tiempo de actividad. Las posiciones reales del GPS se usan para el mapa y las alertas del momento.

```mermaid
stateDiagram-v2
    [*] --> EnMarcha
    EnMarcha --> EnPausa: pausar
    EnPausa --> EnMarcha: reanudar
    EnMarcha --> Finalizado: finalizar
    EnPausa --> Finalizado: finalizar
```

## Datos que guarda el sistema

| Modelo | Qué representa | Relaciones y datos importantes |
| --- | --- | --- |
| `User` | Cuenta registrada | Correo único, nombre, credenciales, rol, estado y fechas. El motivo del modo invitado es permitir pruebas sin crear una cuenta. |
| `IncidentReport` | Peligro informado | Autor opcional, tipo, severidad, descripción, dirección opcional, punto EPSG:4326, estado, peso y contadores. |
| `ReportVote` | Opinión vigente sobre un reporte | Une `User` con `IncidentReport`. La base de datos impide dos votos para la misma combinación. |
| `Bikeway` | Tramo de ciclorruta importado | Nombre opcional y geometría lineal EPSG:4326. |
| `Route` | Una alternativa almacenada por el planificador | Origen y destino como puntos, trazado como línea, distancia, duración, índice, porcentaje y usuario creador opcional. |
| `Trip` | Ejecución de una ruta elegida | Enlaza una `Route` y un usuario opcional. Guarda nombre, estado, tiempos y segundos acumulados sin pausas. |

En GeoJSON, las coordenadas van como **`[longitud, latitud]`**. Leaflet recibe **`[latitud, longitud]`** al crear marcadores o líneas manualmente. La búsqueda de rutas recibe un objeto con claves `lat` y `lng`. Esta diferencia explica las conversiones en las vistas del frontend y el backend.

## Referencia de la API

La base local es `http://127.0.0.1:8000/api/`. Los recursos geográficos se devuelven como `Feature` para un objeto y como `FeatureCollection` para colecciones. Los recorridos y la cuenta usan JSON convencional.

| Método y recurso | Acceso en esta versión | Función |
| --- | --- | --- |
| `POST /api/auth/register/` | Público | Registra `full_name`, `email` y `password`, con contraseña de al menos ocho caracteres. |
| `POST /api/auth/login/` | Público | Recibe `email` y `password`. Devuelve `access` y `refresh`. |
| `POST /api/auth/refresh/` | Con token de renovación | Recibe `refresh` y devuelve un nuevo token de acceso. |
| `GET /api/auth/me/` | Con sesión | Devuelve nombre, correo, rol, fecha de creación y número de reportes y recorridos. |
| `GET /api/reports/` | Público | Lista reportes activos. Acepta `type` y `severity`, incluso separados por comas, y `days` para limitar por fecha. |
| `POST /api/reports/` | Público. El token identifica al autor si se envía. | Crea un reporte GeoJSON. |
| `GET /api/reports/{id}/` | Público | Recupera un reporte activo. |
| `PUT`, `PATCH`, `DELETE /api/reports/{id}/` | Público en este prototipo | Permiten modificar campos editables o eliminar un reporte activo por API. La interfaz carece de esos controles. |
| `GET /api/reports/nearby/` | Público | Busca incidentes alrededor de `lat` y `lng`, con `radius` en metros. Predeterminado 300 y máximo 5000. |
| `POST /api/reports/{id}/confirm/` o `/solve/` | Con sesión | Registra el voto. Si aún falta para repetirlo, responde `429` con `retry_after_s`. El reporte incluye `my_vote` y `vote_wait_s`. |
| `POST /api/routes/search/` | Público | Recibe origen, destino y preferencia opcional. Guarda y devuelve tres alternativas. |
| `GET /api/routes/{id}/` | Público | Devuelve una alternativa con su trazado y métricas. |
| `GET /api/zones/unsafe/` | Público | Devuelve polígonos con puntuación menor que `threshold`, cuyo valor por defecto es 60. |
| `GET /api/bikeways/` | Público | Devuelve tramos. `bbox=minLng,minLat,maxLng,maxLat` limita a los que intersectan el área visible. |
| `POST /api/trips/` | Público. El token identifica al dueño si se envía. | Crea un recorrido asociado al ID de una ruta. |
| `GET /api/trips/` | Historial propio con sesión | Para una consulta anónima devuelve una lista vacía. |
| `GET /api/trips/{id}/` | Público en este prototipo | Devuelve el detalle, incluido `elapsed_s`. |
| `PATCH /api/trips/{id}/` | Dueño de la cuenta para recorridos asociados. Público para los anónimos. | Permite pausar, reanudar, finalizar y renombrar. |

### Ejemplos de cuerpos JSON

Envía este cuerpo a `POST /api/routes/search/` para buscar alternativas.

```json
{
  "origin": { "lat": 4.6097, "lng": -74.0817 },
  "destination": { "lat": 4.6486, "lng": -74.0620 },
  "preference": "safest"
}
```

Las preferencias son `safest`, `fastest` y `bikeways`. Cada resultado tiene ID, geometría y propiedades como `kind`, `distance_m`, `duration_s`, `safety_index` y `bikeway_pct`. Usa uno de esos IDs en `POST /api/trips/`, por ejemplo `{"route": 12}` si la respuesta te dio el ID 12. En `PATCH /api/trips/{id}/`, envía `{"status": "paused"}` para pausar, `active` para reanudar o `finished` para finalizar. Puedes enviar `{"name": "Casa a la U"}` para renombrarlo.

Envía este cuerpo a `POST /api/reports/` para crear un reporte.

```json
{
  "type": "Feature",
  "geometry": { "type": "Point", "coordinates": [-74.0817, 4.6097] },
  "properties": {
    "type": "pothole",
    "severity": "medium",
    "description": "Bache en el carril derecho."
  }
}
```

Los valores de severidad son `low`, `medium` y `high`. La API admite `theft`, `pothole`, `flooding`, `roadwork`, `harassment`, `accident`, `obstruction` y `other`. El formulario ofrece seis tipos. `harassment` y `obstruction` usan el marcador genérico si aparecen en el mapa.

## Alcance y pendientes

| Área | Estado comprobable en `main` |
| --- | --- |
| Planificación y direcciones | La comparación y el puntaje funcionan con recta y trazados en L. Pendientes el enrutamiento por la red vial, el autocompletado y la navegación giro a giro. |
| Ciclorrutas | El importador y la capa funcionan con datos importados por quien instala la aplicación. El repositorio no incluye un archivo con los tramos de Bogotá. |
| Recorridos | Hay cronómetro, pausa, reanudación, finalización, nombre editable y peligros visuales cercanos. Pendientes los avisos sonoros o de vibración y el registro de la trayectoria GPS. |
| Cuenta y actividad | Se pueden consultar perfil, conteos e historial. Pendientes edición de perfil, recuperación de contraseña y reputación. |
| Reportes | Hay creación, filtros y votación. Quedan pendientes los controles en Vue para editar y borrar reportes propios, las comprobaciones de autoría para modificación y borrado por API y un proceso de denuncia y moderación. |
| Administración | Django Admin lista y permite gestionar usuarios, incidentes, votos, ciclorrutas, rutas y recorridos según los permisos de la cuenta. Quedan pendientes un panel dentro de Vue, una cola de moderación y un tablero de estadísticas. |

El modo invitado y las operaciones públicas de escritura o lectura de detalles son parte del entorno de prueba. Los permisos de esos endpoints deben revisarse antes de usar esta versión con datos de usuarios reales.

## Orden sugerido para leer el código

1. Empieza en [`router/index.js`][router] y [`App.vue`][app] para ubicar la entrada, las pantallas y el menú.
2. Sigue una búsqueda en [`RutasView.vue`][routes-screen]. Pasa a [`core/urls.py`][urls], busca `RouteSearchView` en [`views.py`][views] y lee `plan_routes()` en [`services.py`][services].
3. Revisa [`models.py`][models] y [`serializers.py`][serializers] para distinguir lo que se guarda de lo que la API devuelve.
4. Sigue la creación de un reporte desde [`ReportarView.vue`][report-screen] y su visualización desde [`IncidentesView.vue`][incidents-screen]. Busca en la API `perform_create()` y `_vote()`.
5. Termina con [`RecorridoView.vue`][trip-screen], `TripViewSet` y `Trip.elapsed_s()`. Entre los tres se ve cómo la interfaz, el endpoint y el modelo coordinan el cronómetro.

## Equipo

Diego Alejandro Arévalo Guevara, Brayan Camilo Gamba Herrera, Andrés Sebastian Sanchez Quintero, Juan Carlos Manrique Benavides y Johan Alexander Peña Ortiz.

[snapshot]: https://github.com/bgambah/BiciSegura/commit/9030f7db2b01a26a724e1dbf49bfe9779519179a
[compose]: https://github.com/bgambah/BiciSegura/blob/9030f7db2b01a26a724e1dbf49bfe9779519179a/docker-compose.yml
[settings]: https://github.com/bgambah/BiciSegura/blob/9030f7db2b01a26a724e1dbf49bfe9779519179a/backend/bicisegura_api/settings.py
[map]: https://github.com/bgambah/BiciSegura/blob/9030f7db2b01a26a724e1dbf49bfe9779519179a/frontend/src/lib/map.js
[loader]: https://github.com/bgambah/BiciSegura/blob/9030f7db2b01a26a724e1dbf49bfe9779519179a/backend/core/management/commands/load_bikeways.py
[manage]: https://github.com/bgambah/BiciSegura/blob/9030f7db2b01a26a724e1dbf49bfe9779519179a/backend/manage.py
[project]: https://github.com/bgambah/BiciSegura/tree/9030f7db2b01a26a724e1dbf49bfe9779519179a/backend/bicisegura_api
[urls]: https://github.com/bgambah/BiciSegura/blob/9030f7db2b01a26a724e1dbf49bfe9779519179a/backend/core/urls.py
[views]: https://github.com/bgambah/BiciSegura/blob/9030f7db2b01a26a724e1dbf49bfe9779519179a/backend/core/views.py
[serializers]: https://github.com/bgambah/BiciSegura/blob/9030f7db2b01a26a724e1dbf49bfe9779519179a/backend/core/serializers.py
[services]: https://github.com/bgambah/BiciSegura/blob/9030f7db2b01a26a724e1dbf49bfe9779519179a/backend/core/services.py
[models]: https://github.com/bgambah/BiciSegura/blob/9030f7db2b01a26a724e1dbf49bfe9779519179a/backend/core/models.py
[migrations]: https://github.com/bgambah/BiciSegura/tree/9030f7db2b01a26a724e1dbf49bfe9779519179a/backend/core/migrations
[admin]: https://github.com/bgambah/BiciSegura/blob/9030f7db2b01a26a724e1dbf49bfe9779519179a/backend/core/admin.py
[frontend-main]: https://github.com/bgambah/BiciSegura/blob/9030f7db2b01a26a724e1dbf49bfe9779519179a/frontend/src/main.js
[app]: https://github.com/bgambah/BiciSegura/blob/9030f7db2b01a26a724e1dbf49bfe9779519179a/frontend/src/App.vue
[router]: https://github.com/bgambah/BiciSegura/blob/9030f7db2b01a26a724e1dbf49bfe9779519179a/frontend/src/router/index.js
[api]: https://github.com/bgambah/BiciSegura/blob/9030f7db2b01a26a724e1dbf49bfe9779519179a/frontend/src/lib/api.js
[screens]: https://github.com/bgambah/BiciSegura/tree/9030f7db2b01a26a724e1dbf49bfe9779519179a/frontend/src/views
[index]: https://github.com/bgambah/BiciSegura/blob/9030f7db2b01a26a724e1dbf49bfe9779519179a/frontend/index.html
[public]: https://github.com/bgambah/BiciSegura/tree/9030f7db2b01a26a724e1dbf49bfe9779519179a/frontend/public
[style]: https://github.com/bgambah/BiciSegura/blob/9030f7db2b01a26a724e1dbf49bfe9779519179a/frontend/src/style.css
[markers]: https://github.com/bgambah/BiciSegura/tree/9030f7db2b01a26a724e1dbf49bfe9779519179a/frontend/src/assets/markers
[package]: https://github.com/bgambah/BiciSegura/blob/9030f7db2b01a26a724e1dbf49bfe9779519179a/frontend/package.json
[vite]: https://github.com/bgambah/BiciSegura/blob/9030f7db2b01a26a724e1dbf49bfe9779519179a/frontend/vite.config.js
[docs]: https://github.com/bgambah/BiciSegura/tree/9030f7db2b01a26a724e1dbf49bfe9779519179a/docs
[routes-screen]: https://github.com/bgambah/BiciSegura/blob/9030f7db2b01a26a724e1dbf49bfe9779519179a/frontend/src/views/RutasView.vue
[report-screen]: https://github.com/bgambah/BiciSegura/blob/9030f7db2b01a26a724e1dbf49bfe9779519179a/frontend/src/views/ReportarView.vue
[incidents-screen]: https://github.com/bgambah/BiciSegura/blob/9030f7db2b01a26a724e1dbf49bfe9779519179a/frontend/src/views/IncidentesView.vue
[trip-screen]: https://github.com/bgambah/BiciSegura/blob/9030f7db2b01a26a724e1dbf49bfe9779519179a/frontend/src/views/RecorridoView.vue
[workshop-1]: https://github.com/bgambah/BiciSegura/blob/9030f7db2b01a26a724e1dbf49bfe9779519179a/docs/Workshop_1.pdf
[workshop-2]: https://github.com/bgambah/BiciSegura/blob/9030f7db2b01a26a724e1dbf49bfe9779519179a/docs/Workshop_2.pdf
[workshop-2a]: https://github.com/bgambah/BiciSegura/blob/9030f7db2b01a26a724e1dbf49bfe9779519179a/docs/Workshop_2_part_1.pdf
[workshop-2b]: https://github.com/bgambah/BiciSegura/blob/9030f7db2b01a26a724e1dbf49bfe9779519179a/docs/Workshop_2_part_2.pdf
