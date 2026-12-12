# BiciSegura

BiciSegura es una aplicación web para **planificar recorridos en bicicleta en Bogotá**. Permite comparar trazados por duración, cobertura de ciclorrutas e índice de seguridad comunitario. Durante un recorrido puede mostrar incidentes cercanos y recalcular el trazado si detecta un desvío.

Los ciclistas pueden publicar, confirmar y denunciar incidentes, consultar su historial y administrar su perfil. Las cuentas administradoras pueden revisar denuncias, validar o retirar reportes, gestionar cuentas y consultar estadísticas.

## Contenido

- [Ejecutar el proyecto](#ejecutar-el-proyecto)
- [Arquitectura](#arquitectura)
- [Código y orden de lectura](#código-y-orden-de-lectura)
- [Modelo de datos](#modelo-de-datos)
- [Flujos principales](#flujos-principales)
- [Fuentes de información](#fuentes-de-información)
- [Patrones de diseño](#patrones-de-diseño)
- [API REST](#api-rest)
- [Configuración](#configuración)
- [Pruebas y diagnóstico](#pruebas-y-diagnóstico)
- [Estado y documentación del proyecto](#estado-y-documentación-del-proyecto)

## Ejecutar el proyecto

### Instalación automática

Instala [Git](https://git-scm.com/downloads) y [Docker Desktop](https://www.docker.com/products/docker-desktop/) con contenedores Linux y Compose v2 actualizado. Abre Docker y espera a que arranque. Deja libres los puertos 5173 y 5433. En Windows ejecuta

```powershell
git clone --branch f-completas --single-branch https://github.com/bgambah/BiciSegura.git
cd BiciSegura
.\instalar.cmd
```

En Linux o macOS usa `sh instalar.sh` desde la misma carpeta. El instalador construye Vue y Django, inicia PostgreSQL con PostGIS, aplica las migraciones, verifica la conexión a través de Nginx y descarga las ciclorrutas si la tabla está vacía. Si el IDU no responde, repite el instalador más tarde. No necesitas instalar Node, Python ni GDAL en el equipo.

Abre [BiciSegura](http://localhost:5173) y registra una cuenta nueva. Los datos personales y las credenciales de correo del desarrollador no se distribuyen. Para ver el enlace de recuperación en desarrollo ejecuta `docker compose -f docker-compose.yml -f docker-compose.full.yml logs api`. Para detener sin borrar la base usa `docker compose -f docker-compose.yml -f docker-compose.full.yml stop`.

Consulta [Despliegue con HTTPS](docs/despliegue.md) para acceder desde un celular sin tener el PC encendido.

### Opción A · Todo en Docker

Requiere Docker Desktop en ejecución, Docker Compose y acceso a Internet para descargar imágenes y consultar los proveedores. Desde la raíz del repositorio ejecuta:

```powershell
docker compose -f docker-compose.yml -f docker-compose.full.yml up -d --build
docker compose -f docker-compose.yml -f docker-compose.full.yml ps
docker compose -f docker-compose.yml -f docker-compose.full.yml exec api python manage.py load_bikeways --bogota
```

Abre [BiciSegura en localhost:5173](http://localhost:5173). El contenedor del backend aplica las migraciones antes de levantar Django. Nginx sirve Vue y dirige las peticiones de `/api/` y `/admin/` al backend. La importación de ciclorrutas requiere que el servicio `api` esté en ejecución.

Puedes registrar una cuenta de ciclista en la aplicación. Para crear un administrador, ejecuta este comando e inicia sesión con esa cuenta para abrir [Administración](http://localhost:5173/administracion).

```powershell
docker compose -f docker-compose.yml -f docker-compose.full.yml exec api python manage.py createsuperuser
```

### Opción B · PostgreSQL en Docker, Django y Vue en Windows

Esta opción permite editar el código y ver cambios sin reconstruir imágenes. Requiere Docker Desktop, Python 3.12 o posterior, Node.js 24 con npm y las bibliotecas GDAL, GEOS y PROJ de OSGeo4W. Desde la raíz, en una terminal de PowerShell:

```powershell
docker compose up -d db
cd backend
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe manage.py migrate
.\venv\Scripts\python.exe manage.py load_bikeways --bogota
.\venv\Scripts\python.exe manage.py runserver
```

En Windows, Django busca las bibliotecas geográficas en la instalación indicada por `OSGEO4W_ROOT`. Si el valor de [settings.py](backend/bicisegura_api/settings.py) no coincide con tu equipo, define la variable en esa terminal antes de ejecutar `manage.py`. Comprueba también el nombre del archivo de GDAL en la carpeta `bin`. La configuración actual espera `gdal313.dll` y `geos_c.dll`.

En una segunda terminal abierta en la raíz:

```powershell
cd frontend
npm.cmd ci
npm.cmd run dev
```

| Servicio | Dirección en el modo manual |
|---|---|
| Aplicación Vue | [http://localhost:5173](http://localhost:5173) |
| API de Django | [http://127.0.0.1:8000/api/](http://127.0.0.1:8000/api/) |
| Panel técnico de Django | [http://127.0.0.1:8000/admin/](http://127.0.0.1:8000/admin/) |
| PostgreSQL con PostGIS | `127.0.0.1:5433` desde Windows, `db:5432` desde Compose |

En la instalación manual, crea el administrador con `.\venv\Scripts\python.exe manage.py createsuperuser` desde `backend`. En una instalación existente, ejecuta `manage.py migrate` después de actualizar el código para aplicar las migraciones que aún estén pendientes.

### Importar la red de ciclorrutas

`load_bikeways --bogota` descarga la capa del IDU por páginas, comprueba el total de registros, valida las geometrías y reemplaza la capa en una transacción. Si ya tienes el GeoJSON descomprimido, puedes importarlo desde `backend`:

```powershell
.\venv\Scripts\python.exe manage.py load_bikeways "C:\datos\ciclorrutas.geojson" --clear
```

`--clear` reemplaza los tramos anteriores. Indica `--srid` si el archivo usa una proyección distinta de EPSG:4326. El importador acepta líneas y polígonos, incluidas sus variantes múltiples. Hasta que se cargue la red, las búsquedas pueden devolver rutas con `bikeway_pct: null`.

## Arquitectura

BiciSegura tiene un frontend Vue que corre en el navegador, una API REST en Django y una base de datos espacial PostgreSQL con PostGIS. El backend coordina las integraciones cartográficas y los cálculos del proyecto. El navegador obtiene las teselas de OpenStreetMap para dibujar el mapa base.

```mermaid
flowchart LR
    Vue["Vue, Axios y Leaflet"] -->|REST y JWT| Django["Django REST Framework"]
    Vue -->|Teselas| OSM["OpenStreetMap"]
    Django -->|ORM espacial| PostGIS["PostgreSQL y PostGIS"]
    Django -->|HTTP| Proveedores["Catastro, Photon, OSRM y Valhalla"]
```

| Capa | Responsabilidad |
|---|---|
| **Presentación** | Vue 3 y Vue Router administran pantallas y formularios. Leaflet dibuja marcadores, recorridos y capas. Axios envía solicitudes y administra la renovación del token. Vite sirve el frontend en desarrollo y lo compila para Docker. |
| **HTTP y autorización** | Django REST Framework resuelve la URL y ejecuta la vista. Los serializadores convierten JSON o GeoJSON en datos validados, y transforman objetos del modelo en respuestas. SimpleJWT y los permisos verifican la sesión, el rol y la propiedad de los recursos. |
| **Lógica de negocio** | Los servicios calculan cobertura, vigencia e índice de seguridad. Las estrategias ordenan las rutas candidatas. Las vistas coordinan el uso de estos servicios, la persistencia y los errores HTTP. |
| **Persistencia** | El ORM de GeoDjango guarda cuentas, reportes e historial. PostGIS permite filtrar por distancia o intersección espacial. GDAL y GEOS se usan, entre otras cosas, para reproyectar e intersectar geometrías al evaluar una ruta. |
| **Operación** | El Compose completo reúne API, frontend, base de datos y mantenimiento. El servicio de mantenimiento corre al arrancar y vuelve a ejecutarse cada 24 horas. Actualiza reportes vencidos, limpia registros técnicos vencidos y, si el mantenimiento termina correctamente, crea una copia lógica con `pg_dump` en el volumen `backups`. |

En modo manual, el navegador llama a Django por el puerto 8000. En el Compose completo llama a `/api` en el mismo origen del frontend y Nginx reenvía la solicitud. [Configuración de Nginx](frontend/nginx.conf) · [Compose completo](docker-compose.full.yml)

## Código y orden de lectura

1. **Empieza por la aplicación en el navegador.** [main.js](frontend/src/main.js) monta Vue. [App.vue](frontend/src/App.vue) contiene la interfaz común y [el router](frontend/src/router/index.js) asigna URLs a pantallas. [api.js](frontend/src/lib/api.js) centraliza las peticiones y [map.js](frontend/src/lib/map.js) prepara Leaflet, los tipos de incidentes y sus íconos.
2. **Sigue una búsqueda de ruta.** [RutasView.vue](frontend/src/views/RutasView.vue) recoge los puntos y las preferencias. [AddressInput.vue](frontend/src/components/AddressInput.vue) implementa las sugerencias y [ElegirRutaView.vue](frontend/src/views/ElegirRutaView.vue) dibuja y compara las opciones.
3. **Cruza al backend.** [urls.py del proyecto](backend/bicisegura_api/urls.py) conecta el prefijo `/api/` con [las URLs de core](backend/core/urls.py). Busca el endpoint en [views.py](backend/core/views.py) y revisa [serializers.py](backend/core/serializers.py) para ver el contrato y [models.py](backend/core/models.py) para ver la persistencia.
4. **Entiende el cálculo y sus dependencias.** Lee [providers.py](backend/core/providers.py), [services.py](backend/core/services.py), [route_strategies.py](backend/core/route_strategies.py) y [rules.py](backend/core/rules.py). Ahí están la integración con los motores ciclistas, los cálculos espaciales, el ordenamiento y las reglas configuradas en código.
5. **Revisa el resto por dominio.** Usa [account_views.py](backend/core/account_views.py), [authentication.py](backend/core/authentication.py) y [permissions.py](backend/core/permissions.py) para cuentas y acceso, [moderation.py](backend/core/moderation.py) para administración, y [report_lifecycle.py](backend/core/report_lifecycle.py) para vigencia. [tests.py](backend/core/tests.py) contiene ejemplos ejecutables de los flujos.

| URL de Vue | Pantalla y archivo |
|---|---|
| `/login` | Registro e inicio de sesión en [LoginView.vue](frontend/src/views/LoginView.vue) |
| `/recuperar`, `/restablecer` | Solicitud y confirmación de recuperación en [PasswordResetView.vue](frontend/src/views/PasswordResetView.vue) |
| `/`, `/elegir` | Planificación y comparación en [RutasView.vue](frontend/src/views/RutasView.vue) y [ElegirRutaView.vue](frontend/src/views/ElegirRutaView.vue) |
| `/recorrido/:id` | Navegación activa y detalle en [RecorridoView.vue](frontend/src/views/RecorridoView.vue) |
| `/incidentes`, `/reportar` | Mapa y creación de reportes en [IncidentesView.vue](frontend/src/views/IncidentesView.vue) y [ReportarView.vue](frontend/src/views/ReportarView.vue) |
| `/perfil` | Perfil, historial y reportes propios en [PerfilView.vue](frontend/src/views/PerfilView.vue) |
| `/administracion` | Moderación, cuentas y estadísticas en [AdminView.vue](frontend/src/views/AdminView.vue) |

El panel técnico `/admin/` pertenece a Django. Sus modelos registrados se configuran en [admin.py](backend/core/admin.py). Las migraciones del esquema están en [core/migrations](backend/core/migrations).

## Modelo de datos

| Modelo | Qué representa y con qué se relaciona |
|---|---|
| `User` | Cuenta identificada por correo, con rol, estado, consentimiento, preferencias y datos opcionales de ciclismo. |
| `RouteSearch` | Búsqueda de un usuario. Agrupa alternativas, preferencias y las etiquetas de origen y destino. |
| `Route` | Alternativa calculada, con origen y destino como puntos, trazado como línea y métricas de duración, distancia, seguridad y cobertura. |
| `Trip` | Recorrido iniciado por un usuario a partir de una ruta seleccionada. Guarda su estado, los tiempos del cronómetro y la referencia al trazado vigente. |
| `IncidentReport` | Incidente georreferenciado con descripción, categoría, severidad, vigencia y estado de moderación. |
| `ReportVote` | Voto de confirmación o solución. La base admite un único voto vigente por par de usuario y reporte. |
| `ReportFlag` | Denuncia de un reporte. Cada usuario puede denunciar el mismo reporte una vez. |
| `Bikeway` | Geometría de un tramo de la capa oficial de ciclorrutas. |
| `ReportSubmission` | Registro de cada envío para aplicar el límite por usuario incluso si se borra el reporte. |
| `RevokedSession` | Identificador de una sesión revocada y su fecha de expiración. |

Una **búsqueda** agrupa alternativas. Una **ruta** describe un trazado y sus métricas. Un **recorrido** registra lo que ocurre cuando un usuario decide seguir una de las rutas. Esta distinción permite guardar comparaciones que el usuario todavía no ha iniciado y recalcular un recorrido sin crear otro historial.

Las geometrías se guardan en **EPSG:4326**. GeoJSON usa `[longitud, latitud]`, los endpoints de búsqueda aceptan objetos `{lat, lng}` y las capas de Leaflet que reciben pares usan `[latitud, longitud]`. Los cálculos de cobertura y seguridad reproyectan las geometrías de interés a EPSG:3116 para medir en metros.

## Flujos principales

### 1. Buscar una dirección y calcular una ruta

1. En `RutasView.vue` selecciona el origen y el destino. Puedes usar sugerencias, señalar un punto del mapa o usar el GPS para el origen. El componente de autocompletado espera una pausa al escribir y cancela peticiones anteriores para evitar que una respuesta atrasada sobrescriba la lista actual.
2. `GET /api/addresses/suggest/` interpreta nomenclatura como `Calle 186 # 7-69`. Para direcciones estructuradas consulta Catastro si puede identificar la vía y la referencia cruzada. Para nombres de lugares o como respaldo usa Photon. Si una dirección completa solo tiene una sugerencia de respaldo, la interfaz la identifica como **ubicación aproximada**.
3. `POST /api/routes/search/` comprueba que los puntos sean distintos y estén dentro del límite distrital incluido en el repositorio. Usa OSRM en las búsquedas habituales y Valhalla cuando se activa un filtro de vía. El perfil del ciclista ajusta la estimación de tiempo. Con Valhalla también se consideran el tipo de bicicleta, las pendientes y los filtros de vía que el ciclista seleccione.
4. `plan_routes` evalúa las alternativas con los incidentes activos y las ciclorrutas cercanas. Aplica tres estrategias para elegir las mejores por seguridad, tiempo y cobertura. Conserva también otras opciones viables cuando el proveedor las devuelve.
5. Django guarda la búsqueda y sus alternativas en una transacción y devuelve una colección GeoJSON. La comparación inicial reutiliza las alternativas recién calculadas. El perfil muestra tres búsquedas y tres recorridos recientes, además de los favoritos. Al reabrirlos, la API actualiza la seguridad y la cobertura.

```mermaid
flowchart TD
    Puntos["Validar origen y destino"] --> Motor{"Filtros de vía activos"}
    Motor -->|Sí| Valhalla["Solicitar trazados a Valhalla"]
    Motor -->|No| OSRM["Solicitar trazados a OSRM"]
    OSRM --> Evaluacion["Calcular métricas y elegir alternativas"]
    Valhalla --> Evaluacion
    Evaluacion --> Comparacion["Guardar resultados y mostrarlos en Vue"]
```

El proveedor decide cuántas alternativas viables hay. Una misma geometría puede ganar varias categorías y la pantalla agrupa sus etiquetas. El detalle y el historial se consultan bajo los permisos de la cuenta.

### 2. Interpretar las métricas

| Métrica | Cómo se obtiene |
|---|---|
| **Distancia** | Metros reportados por el motor ciclista para el trazado completo. |
| **Duración** | Mayor valor entre el tiempo del proveedor ajustado al perfil y el tiempo sobre la distancia a la velocidad de referencia del ciclista. Sin datos de perfil se usan 15 km/h. |
| **Cobertura de ciclorrutas** | Porcentaje de la longitud del trazado que intersecta la cobertura de los tramos oficiales con una tolerancia de 8 m. La cobertura se combina para evitar contar dos veces las zonas superpuestas. |
| **Índice de seguridad** | Puntaje de 0 a 100. La ruta combina **70 % del promedio por longitud de los tramos** y **30 % del tramo de menor puntuación**. La pantalla usa umbrales de 70 y 40 para acompañar el número con color. |

Para calcular la seguridad, cada tramo parte de 100. Los incidentes activos a 100 m o menos restan según su tipo y severidad. A partir de tres confirmaciones se aplica un factor de 1,5. El peso se reduce a la mitad cada 14 días desde la creación o última confirmación. Cuando existe penalización, la cobertura de ciclorruta puede aportar hasta 15 puntos en proporción a lo que cubre del tramo. El puntaje se limita al intervalo de 0 a 100.

El índice refleja los datos comunitarios disponibles. Una ruta de 100 puede corresponder a un trazado sin incidentes registrados en su entorno. La capa de calor agrupa reportes activos creados en los últimos 14 días. La de zonas inseguras se calcula sobre reportes vigentes en celdas de unos 550 m y muestra las que quedan por debajo de 40 por defecto.

### 3. Iniciar un recorrido y recalcular ante un desvío

`POST /api/trips/` recibe el identificador de una ruta y crea un recorrido. Django conserva el tiempo acumulado y el momento de la última reanudación. Vue muestra `elapsed_s` y actualiza el cronómetro mientras el estado es `active`. Pausar acumula el tiempo desde la última reanudación. Finalizar registra el cierre y deja el recorrido en el historial.

El navegador usa el GPS durante el recorrido activo y consulta los incidentes dentro de 300 m. La posición real requiere permiso de geolocalización. La interfaz permite habilitar sonido y, según el dispositivo, vibración.

Para recalcular, la vista exige dos lecturas fuera del trazado que superen 50 m más el margen de precisión. El servidor vuelve a comprobar el desvío, conserva el destino y elige la alternativa con mayor seguridad. Actualiza la ruta asociada al mismo recorrido, de modo que el cronómetro y el identificador del recorrido se mantienen.

### 4. Publicar, votar y moderar incidentes

- Al publicar, la API valida tipo, severidad, descripción y posición. Limita cada cuenta a **cinco envíos por hora**. Si detecta un reporte activo del mismo tipo dentro de 50 m y publicado en las últimas 24 horas, devuelve `409` con ese reporte. La interfaz permite confirmarlo o continuar con un reporte distinto.
- Un ciclista puede confirmar un reporte ajeno o indicar que se solucionó. Después de una hora puede cambiar su voto. Tres votos vigentes de solución marcan el reporte como resuelto. Los reportes activos sin confirmación durante 60 días pierden vigencia.
- Los ciclistas pueden consultar y gestionar sus reportes desde el perfil. Los reportes se pueden denunciar con un motivo. La cola de administración permite validar, editar o retirar reportes y registrar la revisión de denuncias.
- La reputación otorga cinco puntos por reporte vigente o resuelto que otro usuario haya confirmado o que un administrador haya validado, más dos por confirmación vigente de otro usuario. El nivel cambia a Colaborador con 15 puntos y a Referente con 50.

### 5. Iniciar sesión y consultar información privada

El registro exige correo único, contraseña válida y aceptación del aviso de privacidad. El inicio de sesión entrega un JWT de acceso de 30 minutos y uno de renovación de un día. El cliente adjunta `Authorization: Bearer <token>` a las peticiones, intenta renovar el acceso si recibe un `401` y vuelve al inicio de sesión si la renovación falla.

La API verifica el rol y la propiedad de cada recurso privado. **Cerrar sesión** desde el perfil revoca la sesión actual en el servidor. El historial de búsquedas y recorridos pertenece a su cuenta. La eliminación voluntaria de la cuenta ciclista requiere confirmación y contraseña actual. Quita el historial y desvincula la autoría de los reportes comunitarios.

## Fuentes de información

| Fuente | Uso en BiciSegura |
|---|---|
| [OpenStreetMap](https://www.openstreetmap.org/copyright) | Mapa base servido al navegador y datos cartográficos usados por los motores ciclistas. |
| [OSRM de FOSSGIS](https://routing.openstreetmap.de/about.html) | Motor por defecto para calcular alternativas con perfil ciclista. |
| [Valhalla](https://valhalla.github.io/valhalla/api/route/api-reference/) | Motor opcional con filtros de superficie y velocidad. Cuando el ciclista los activa, la API consulta los atributos de cada tramo y solo devuelve los trazados que cumplen las restricciones. |
| [Catastro Bogotá · Placa Domiciliaria](https://datosabiertos.bogota.gov.co/dataset/placa-domiciliaria) y [Photon](https://github.com/komoot/photon) | Sugerencias de direcciones distritales y lugares derivados de OpenStreetMap. |
| [IDU · Ciclorruta Bogotá D. C.](https://datosabiertos.bogota.gov.co/dataset/cicloruta-bogota-d-c) | Capa oficial que se importa a PostGIS y se usa para mostrar y estimar cobertura de ciclorruta. |
| [Mapa de Referencia de Bogotá · Municipio](https://serviciosgis.catastrobogota.gov.co/arcgis/rest/services/Mapa_Referencia/Mapa_Referencia/MapServer/47) | Origen del [polígono distrital simplificado](backend/core/data/bogota_boundary.geojson) que se usa para validar puntos. |
| Comunidad de BiciSegura | Reportes, confirmaciones y denuncias almacenados en la base propia. Alimentan el índice, las alertas y la moderación. |

Los adaptadores guardan temporalmente los trazados del proveedor y los resultados de búsqueda de direcciones en la caché de Django. Al buscar una ruta se vuelven a calcular las métricas con la información vigente que esté disponible. Para el mapa de ciclorrutas, el cliente puede pedir únicamente el rectángulo visible.

## Patrones de diseño

| Patrón | Dónde está | Cómo reconocerlo |
|---|---|---|
| **Adapter** | [providers.py](backend/core/providers.py) | OSRM y Valhalla devuelven formatos diferentes. Los adaptadores ofrecen `candidates(origen, destino)` y entregan un formato común con coordenadas, distancia y duración. `plan_routes` consume ese formato y permite pasar un proveedor para pruebas. Catastro y Photon también se normalizan como listas de sugerencias con etiqueta y coordenadas. |
| **Strategy** | [route_strategies.py](backend/core/route_strategies.py) | El diccionario `ROUTE_STRATEGIES` vincula cada preferencia con una función de clasificación. `safest` prioriza el índice, `fastest` la duración y `bikeways` la cobertura. Cada función define sus propios desempates y se aplica al mismo conjunto de candidatos. |
| **Separación por capas** | Vue, vistas, serializadores, servicios y modelos | La vista HTTP organiza la operación, el serializador valida el intercambio y el servicio calcula. Esto permite ajustar pesos, cambiar el proveedor o modificar una pantalla en el módulo correspondiente. |

Por ejemplo, para cambiar el orden de desempate de **Más segura**, empieza por `safest()`. Para cambiar cómo pesa un incidente, revisa `rules.py` y el cálculo en `services.py`. Para agregar un motor ciclista, revisa `BicycleRoutingAdapter`, `ValhallaBicycleAdapter` y la selección de proveedor en `routing_adapter()`.

## API REST

Las rutas de esta sección son relativas a `/api`. El [contrato OpenAPI](docs/openapi.json) incluye métodos, cuerpos y parámetros. Las operaciones privadas requieren el encabezado `Authorization: Bearer <access>`. Las operaciones de administración requieren el rol correspondiente.

| Grupo | Métodos y recursos | Acceso |
|---|---|---|
| Estado del backend | `GET /health/` | Público |
| Registro y tokens | `POST /auth/register/`, `POST /auth/login/`, `POST /auth/refresh/` | Público. La renovación recibe `refresh`. |
| Recuperación | `POST /auth/password/reset/`, `POST /auth/password/reset/confirm/` | Público. La confirmación recibe `uid`, `token` y `password`. |
| Sesión y perfil | `POST /auth/logout/`, `GET/PATCH/DELETE /auth/me/` | Cuenta autenticada. Para borrar una cuenta ciclista, envía `confirm: true` y `current_password`. |
| Direcciones | `GET /addresses/suggest/?q=...` | Cuenta autenticada. Hasta seis sugerencias. |
| Planificación | `GET /routes/capabilities/`, `POST /routes/search/`, `GET /routes/history/`, `GET /routes/choices/?ids=1,2,3`, `GET /routes/favorites/`, `GET /routes/{id}/`, `PATCH /routes/{id}/` | Cuenta autenticada, con acceso privado a las rutas guardadas. |
| Recorridos | `GET/POST /trips/`, `GET/PATCH /trips/{id}/`, `POST /trips/{id}/reroute/` | Cuenta autenticada, con acceso privado a sus recorridos. |
| Reportes | `GET/POST /reports/`, `GET /reports/mine/`, `GET/PUT/PATCH/DELETE /reports/{id}/` | Cuenta autenticada. El autor puede modificar o borrar su reporte si el estado lo permite. |
| Acciones sobre reportes | `POST /reports/{id}/confirm/`, `POST /reports/{id}/solve/`, `POST /reports/{id}/flag/` | Cuenta autenticada, sobre reportes ajenos. La denuncia recibe `reason`. |
| Capas | `GET /reports/nearby/?lat=...&lng=...&radius=300`, `GET /zones/unsafe/?threshold=40`, `GET /bikeways/?bbox=...` | Cuenta autenticada. Usa `heat=1` para la capa de calor y `minLng,minLat,maxLng,maxLat` para el rectángulo. |
| Administración | `GET /management/stats/`, `GET /management/reports/`, `GET /management/reports/{id}/`, `POST /management/reports/{id}/review/`, `GET /management/users/`, `PATCH /management/users/{id}/` | Administrador. La revisión admite `validate`, `edit` o `remove` en `decision`. |

### Ejemplo de búsqueda

Envía este JSON a `POST /api/routes/search/` con un token de acceso. Si omites `preference`, Django usa la que está guardada en el perfil.

```json
{
  "origin": { "lat": 4.6097, "lng": -74.0817 },
  "destination": { "lat": 4.6486, "lng": -74.0620 },
  "origin_label": "Origen de ejemplo",
  "destination_label": "Destino de ejemplo",
  "preference": "safest"
}
```

La respuesta es una `FeatureCollection`. Cada alternativa incluye un `id`, una geometría `LineString` y propiedades como `kind`, `distance_m`, `duration_s`, `safety_index` y `bikeway_pct`. Para iniciar un recorrido envía `{"route": 12}` a `POST /api/trips/`, usando un identificador devuelto por tu búsqueda.

### Ejemplo de reporte

Envía este GeoJSON a `POST /api/reports/`. Los filtros `type`, `severity` y `days` se usan al consultar `GET /api/reports/`.

```json
{
  "type": "Feature",
  "geometry": { "type": "Point", "coordinates": [-74.0817, 4.6097] },
  "properties": {
    "type": "pothole",
    "severity": "medium",
    "description": "Bache que ocupa parte del carril"
  }
}
```

| Código | Cómo interpretarlo |
|---|---|
| `400` | Datos inválidos, como coordenadas fuera del distrito o campos incompletos. |
| `401` / `403` | Sesión ausente o inválida, o cuenta sin permisos para la operación. Las consultas privadas filtradas por propietario también pueden devolver `404`. |
| `409` | Conflicto, como un posible reporte duplicado o un recorrido que cambió mientras se recalculaba. |
| `422` | El motor no encontró una conexión viable en bicicleta. |
| `429` | Límite de solicitudes, envíos o tiempo de espera entre votos. |
| `503` | El proveedor de direcciones o rutas no pudo responder. |

## Configuración

Las variables se leen en [settings.py](backend/bicisegura_api/settings.py) y [map.js](frontend/src/lib/map.js). En PowerShell puedes definirlas antes de arrancar el proceso con la sintaxis `$env:NOMBRE = "valor"`. El Compose completo pasa explícitamente al backend el entorno declarado en su archivo YAML.

| Variable | Para qué sirve |
|---|---|
| `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` | Conexión a PostgreSQL. En el modo manual, Django espera `localhost:5433` por defecto. En Compose conecta al servicio `db:5432`. El nombre y las credenciales locales deben coincidir con el Compose base. |
| `DJANGO_DEBUG`, `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS` | Configuración de Django. Con `DJANGO_DEBUG=False` se requieren una clave de Django y contraseña de base explícitas. Configura los hosts, los orígenes y el servicio HTTPS del entorno. |
| `OSGEO4W_ROOT` | Ubicación de las bibliotecas geográficas de Django cuando se ejecuta directamente en Windows. |
| `BICYCLE_ROUTING_URL`, `VALHALLA_ROUTE_URL` | URLs de los motores ciclistas. En desarrollo, los filtros avanzados usan el servidor público de demostración de Valhalla. Para deshabilitarlos, define la segunda variable como cadena vacía. Al configurar el endpoint `/route` se habilitan los filtros de vía. La misma instancia debe exponer `/trace_attributes`. |
| `ADDRESS_SEARCH_URL`, `DISTRICT_ADDRESS_URL` | URLs de Photon y de la capa de consulta de Catastro. |
| `FRONTEND_URL`, `VITE_API_URL` | La primera se usa en los enlaces de recuperación. La segunda determina a qué URL llama Vue. Docker compila el frontend con `VITE_API_URL=/api`. |
| `EMAIL_BACKEND`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`, `DEFAULT_FROM_EMAIL` | Envío de mensajes de recuperación. La configuración local escribe el mensaje en la consola de Django. Para enviar correo real, configura `EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend` y los datos del servidor SMTP en el entorno. El Compose completo recibe estas variables. |

### Gmail personal en Windows

Desde `backend`, con Django en modo de desarrollo y sin variables de otro servidor SMTP, ejecuta

```powershell
.\venv\Scripts\python.exe manage.py configurar_gmail
```

Activa la verificación en dos pasos de Google y genera una [contraseña de aplicación](https://myaccount.google.com/apppasswords) para BiciSegura. Introduce tu Gmail y esa clave en la terminal. El comando envía una prueba a tu propia cuenta por el puerto 465 (TLS) o, si falla la conexión, por el 587 (STARTTLS). Para comprobar ambos puertos sin credenciales usa `python manage.py configurar_gmail --diagnostico`. Si Gmail acepta el correo, guarda la configuración cifrada con DPAPI en `%LOCALAPPDATA%\BiciSegura\gmail.dpapi`. Reinicia Django con el mismo usuario de Windows.

Para cambiar la cuenta, repite el comando. Para desactivarla, revoca la contraseña en Google, elimina el archivo local y reinicia Django. El enlace de recuperación usa `FRONTEND_URL`, que por defecto apunta a `http://localhost:5173` y se debe abrir en el equipo que ejecuta el frontend.

## Pruebas y diagnóstico

### Comprobaciones para desarrollo

```powershell
# Desde backend, con PostGIS accesible
.\venv\Scripts\python.exe manage.py check
.\venv\Scripts\python.exe manage.py showmigrations core
.\venv\Scripts\python.exe manage.py test core.tests

# Desde frontend
npm.cmd run build
```

Los tests cubren casos de autorización, sesiones, recuperación, reportes, búsquedas, desvíos, geometrías y adaptadores. Las pruebas de proveedores usan respuestas simuladas. [Suite del backend](backend/core/tests.py)

Para validar los archivos Docker sin arrancar contenedores, ejecuta `docker compose -f docker-compose.yml -f docker-compose.full.yml config --quiet` desde la raíz.

### Recorrido de prueba para una primera visita

1. Registra una cuenta, inicia sesión y selecciona dos puntos en Bogotá, por ejemplo **Parque de la 93** y **Parque El Virrey**, usando las sugerencias o el mapa.
2. Busca rutas. Compara distancia, tiempo y seguridad. Con la red del IDU importada, activa **Mostrar ciclorrutas oficiales** y revisa el porcentaje.
3. Inicia un recorrido, páusalo, reanúdalo y finalízalo. En **Perfil** deben aparecer la búsqueda reciente y el recorrido.
4. Para revisar el flujo comunitario, crea un incidente con una cuenta de prueba, confirma o denuncia el reporte con otra, y abre la cola con una cuenta administradora.
5. Para probar la recuperación, solicita el enlace desde el inicio de sesión. Con la configuración local, busca el mensaje en la terminal de Django o en los logs del servicio `api`.

| Síntoma | Dónde empezar |
|---|---|
| Django falla al conectar con PostGIS | Confirma que Docker Desktop esté activo, que el contenedor `db` figure en `docker compose ps` y que la configuración manual apunte al puerto 5433. Si el error menciona una tabla, revisa las migraciones aplicadas. |
| Django falla al cargar GDAL o GEOS en Windows | Verifica `OSGEO4W_ROOT`, el nombre de las DLL y la instalación de OSGeo4W. El modo Docker completo trae estas bibliotecas en su imagen del backend. |
| La interfaz carga y la API devuelve errores | Comprueba `/api/health/` y los logs del backend. En modo manual revisa la URL de la API, el puerto de Vite y `CORS_ALLOWED_ORIGINS`. |
| El buscador no sugiere un punto | La cobertura de Catastro y Photon varía. Prueba la nomenclatura completa o señala el punto sobre el mapa. Si aparece `503`, revisa la disponibilidad del proveedor. |
| El porcentaje de ciclorrutas figura sin datos | Verifica que la importación del IDU terminó correctamente en la misma base de datos que usa Django. |
| No aparece la sección de administración | Accede con la cuenta creada por `createsuperuser` y comprueba el rol que devuelve `/api/auth/me/`. |
| El enlace de recuperación no llega al correo | Con el backend de consola, el mensaje aparece en los logs de Django. Para correo real, verifica que se haya configurado SMTP. |

## Estado y documentación del proyecto

- La [matriz de requisitos](docs/revision-requisitos.md) explica qué está implementado, qué requiere configuración y qué está pendiente de verificar.
- El [contrato OpenAPI](docs/openapi.json) documenta los recursos HTTP que consume Vue.
- Los documentos de diseño conservan el alcance y las decisiones originales del equipo. [Workshop 1](docs/Workshop_1.pdf) · [Workshop 2](docs/Workshop_2.pdf) · [Parte 1](docs/Workshop_2_part_1.pdf) · [Parte 2](docs/Workshop_2_part_2.pdf)

La cobertura oficial requiere cargar el dataset. Las preferencias avanzadas de vía requieren una instancia de Valhalla configurada, y el ajuste explícito por pendiente requiere datos de elevación. La matriz recoge también las validaciones pendientes de rendimiento bajo carga, cobertura de pruebas y despliegue completo.

## Equipo

* Diego Alejandro Arévalo Guevara

* Brayan Camilo Gamba Herrera

* Andrés Sebastian Sanchez Quintero

* Juan Carlos Manrique Benavides

* Johan Alexander Peña Ortiz
