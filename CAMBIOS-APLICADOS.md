# Cambios aplicados — BiciSegura

Esta versión incorpora correcciones sobre el ZIP recibido. No se han cambiado las funcionalidades principales de búsqueda, mapas, favoritos ni recorridos.

## 1. Mapas y CSP

- `backend/core/security_headers.py`: permite explícitamente `https://tile.openstreetmap.org` y mantiene el comodín para subdominios.
- `frontend/nginx.conf`: aplica las mismas cabeceras de seguridad cuando el frontend se sirve mediante Nginx en Docker Compose.

## 2. Consultas de elevación

- `backend/core/services.py`: `_climbs()` ahora captura el fallo de elevación por alternativa. Si una consulta falla, esa alternativa continúa sin ajuste por pendiente y no descarta el resultado de las demás.
- Se conserva la desactivación mediante `ELEVATION_API_URL=` en el entorno. No se cambió el tiempo de espera ni se introdujo concurrencia; conviene medir antes de aumentar la carga del proveedor.

## 3. Favoritos independientes del historial

- `backend/core/models.py`: `Route` ahora almacena `origin_label`, `destination_label` y `route_options`.
- `backend/core/migrations/0016_route_favorite_metadata.py`: crea esos campos y copia los datos existentes desde `RouteSearch` para las rutas que todavía tienen búsqueda asociada.
- `backend/core/views.py`: al crear una ruta se copian los metadatos; favoritos y exportaciones usan los datos guardados en la ruta; al iniciar un recorrido se recuperan las opciones guardadas; el recálculo conserva etiquetas y opciones.
- `backend/core/tests_requirements.py`: agrega una prueba para verificar que una favorita conserva etiquetas y opciones después de purgar la búsqueda y que puede iniciar un recorrido.

## 4. Copias de seguridad y aviso de privacidad

- `frontend/src/views/PrivacidadView.vue`: se retiró la promesa de que producción conserva siete copias diarias. El aviso ahora indica que la aplicación no garantiza ese mecanismo en producción.
- `backend/core/views.py` y `backend/bicisegura_api/settings.py`: se eliminó del endpoint público y de configuración la cifra de siete copias, que podía interpretarse como una garantía de producción.
- Se actualizó `PRIVACY_POLICY_VERSION` a `2026-12-13`.
- El mecanismo `backend/maintenance.sh` y el servicio `maintenance` de Docker Compose se mantienen para el entorno que sí los configura. No se agregó un servicio de copias para Render porque el proyecto no incluye un almacenamiento externo persistente ni credenciales/configuración para implementarlo de forma segura.

## 5. Validaciones realizadas

- Sintaxis Python: analizados los 51 archivos `.py` con `ast.parse`, sin errores.
- Nginx: `nginx -t` pasó usando una copia temporal de la configuración con el upstream `api` sustituido por `127.0.0.1`. La validación directa en este entorno no puede resolver el nombre de servicio `api`, que existe dentro de Docker Compose.
- No fue posible ejecutar `manage.py check` ni la suite de Django: el entorno de revisión no tiene Django instalado (`ModuleNotFoundError: No module named 'django'`). Por tanto, las pruebas nuevas están añadidas, pero quedan pendientes de ejecución en el entorno del proyecto con sus dependencias y PostGIS disponibles.

## 6. Pasos al integrar

1. Reemplazar los archivos del proyecto con esta versión o revisar el diff antes de integrar.
2. Ejecutar las migraciones (`python manage.py migrate`; en Render se ejecutan desde `start-web.sh` al iniciar).
3. Ejecutar las pruebas del backend, especialmente `core.tests_requirements`.
4. Probar mapas en Render y Docker Compose; confirmar en la consola del navegador que no hay bloqueos CSP.
5. Probar una ruta favorita antigua, eliminar su búsqueda de prueba y verificar que conserva origen, destino y opciones al iniciar un recorrido.
6. Si se requiere ofrecer copias de seguridad en producción, implementar y probar un destino persistente externo y restauraciones antes de volver a prometerlas en el aviso de privacidad.
