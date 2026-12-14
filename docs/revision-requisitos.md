# Revisión de requisitos de BiciSegura

Alcance basado en los RF, RNF, historias y anexo de [Workshop 1](Workshop_1.pdf), contrastado con el diseño de [Workshop 2](Workshop_2.pdf) y sus partes [1](Workshop_2_part_1.pdf) y [2](Workshop_2_part_2.pdf). La especificación de la API está en [OpenAPI](openapi.json).

## Requisitos funcionales

| ID | Estado | Implementación y verificación |
|---|---|---|
| RF-01 | Implementado | Registro con correo único, validación de contraseña y aceptación expresa del aviso. |
| RF-02 | Implementado | Sesión JWT con vencimiento. Al cerrar sesión se revocan el acceso y la renovación de la sesión actual. |
| RF-03 | Implementado | Permisos de ciclista y administrador aplicados en la API. |
| RF-04 | Requiere configuración | Enlace de un solo uso y vigencia de una hora. SMTP debe configurarse para correo real. |
| RF-05 | Implementado | Edición del perfil y preferencia por defecto. La eliminación pide contraseña y confirmación, borra historial y conserva incidentes sin cuenta autora. |
| RF-06 | Implementado | Las últimas 20 búsquedas se abren desde el perfil. También se muestra el historial de recorridos. |
| RF-07 | Implementado | Mapa interactivo basado en OpenStreetMap. |
| RF-08 | Implementado | Catastro, Photon y punto en el mapa. La API comprueba las coordenadas contra el polígono distrital simplificado de la capa Municipio 47, código 11001. |
| RF-09 | Implementado | GPS para el origen y la ubicación de un reporte. |
| RF-10 | Implementado | Alternativas ciclistas de OSRM, con Valhalla opcional. El motor cartográfico decide cuántas alternativas viables devuelve. |
| RF-11 | Implementado | Comparación de distancia, tiempo, seguridad y cobertura. |
| RF-12 | Configurable | Tres estrategias de ordenamiento. Los filtros de vía requieren una instancia Valhalla con `route` y `trace_attributes`. Se verifican superficie y velocidad en los tramos de las alternativas. |
| RF-13 | Parcial | Cobertura calculada con la capa del IDU y tiempo con referencia de 15 km/h y duración del motor. El ajuste explícito por pendientes mayores al 5 % necesita cotas de elevación. La cobertura oficial necesita la importación inicial. |
| RF-14 | Implementado | Índice por tramos con pesos por severidad y tipo, antigüedad, confirmaciones y cobertura ciclista. Combina 70 % del promedio ponderado por distancia y 30 % del tramo de menor puntuación. |
| RF-15 | Implementado | Escala 0–100 con número visible y cortes 70/40. |
| RF-16 | Implementado | Decaimiento de vida media 14 días y expiración de reportes activos a los 60 días sin confirmación. Se filtran aun cuando todavía no se ha ejecutado el mantenimiento. |
| RF-17 | Implementado | Marcadores, detalle y filtros de tipo, severidad y fecha. |
| RF-18 | Requiere datos | Capa activable en Incidentes y en la comparación, sujeta a que se cargue el dataset oficial. |
| RF-19 | Implementado | Celdas de concentración de reportes recientes y zonas con índice inferior a 40. |
| RF-20 | Implementado | Inicio, pausa, reanudación y finalización, con cronómetro y posición GPS. |
| RF-21 | Implementado | Alertas a 300 m, con consulta cada cinco segundos durante recorridos activos. Tras dos lecturas fiables fuera de la ruta, el sistema recalcula hacia el mismo destino y conserva el recorrido y su cronómetro. |
| RF-22 | Implementado | Ubicación, tipo, severidad y descripción validados en la API. |
| RF-23 | Implementado | Hasta 5 envíos por hora, aun si se borran reportes. Advierte de coincidencias del mismo tipo a 50 m durante 24 horas y permite confirmar el existente. |
| RF-24 | Implementado | Un voto vigente por cuenta y reporte. Tres votos distintos de solución resuelven el incidente. |
| RF-25 | Implementado | Estados e historial de reportes propios, con edición o retiro según permisos. |
| RF-26 | Implementado | Denuncia de reporte ajeno con motivo y control de duplicados. |
| RF-27 | Implementado | Búsqueda, suspensión, reactivación y baja. |
| RF-28 | Implementado | Validación, edición y retiro moderado, con revisión de denuncias. |
| RF-29 | Implementado | Estadísticas de cuentas, actividad reciente, zonas con accidentes reportados, elección de rutas, proporción de llegadas y error medio del tiempo estimado. |

## Requisitos no funcionales

| ID | Estado | Evidencia o trabajo pendiente |
|---|---|---|
| RNF-01 | Por medir | Medir interactividad del mapa en dispositivo real y red limitada a 10 Mbps. |
| RNF-02 | Por medir | La aplicación evita pedir al navegador las geometrías una segunda vez y filtra la cobertura por trayecto. Falta medir p90 de ruta completa en PostGIS y con el proveedor configurado. |
| RNF-03 | Por medir | Falta medir p95 de operaciones comunes a 50 usuarios con una instalación de prueba. No usar motores públicos para una prueba de carga. |
| RNF-04 | Parcial | Hash de Django y redirección HTTPS al deshabilitar DEBUG. El certificado y el proxy TLS pertenecen al despliegue. |
| RNF-05 | Implementado | JWT con vencimiento y autorización de recursos privados y de administración. |
| RNF-06 | Por auditar | Se usan consultas ORM, validación, permisos y renderizado escapado. Falta una auditoría integral de seguridad. |
| RNF-07 | Parcial | Proveedores, correo y credenciales pueden configurarse por entorno; `.env.example` lista las variables. El código y el Compose base aún contienen una clave y una contraseña de desarrollo. La configuración real debe usar secretos del entorno. |
| RNF-08 | Implementado | Límite de inicio de sesión por IP y bloqueo por cuenta tras 5 fallos durante 15 minutos. Límite transaccional de envíos de reportes. |
| RNF-09 | Parcial | Aviso y consentimiento en el registro, política en `/privacidad.html`, acceso privado al historial y borrado de cuenta. La política identifica al responsable (Equipo de BiciSegura, domicilio en Bogotá D.C., correo bicisegura@gmail.com), fija la vigencia desde el 14 de diciembre de 2026 y dirige el servicio a mayores de 18 años. Faltan la dirección y el teléfono del responsable que pide el artículo 13 del Decreto 1377 de 2013. La edad mínima se declara, pero no se verifica en el registro. |
| RNF-10 | Parcial | El mapa enlaza las fuentes y licencias, incluida la CC BY 4.0 de ciclorrutas. El proyecto usa Photon y OSRM en lugar de Nominatim y ORS. Los límites de los servicios públicos aplican a cada despliegue. |
| RNF-11 | Por verificar | Vistas en español. Inicio de sesión, registro, recuperación, rutas, incidentes, reportar, perfil y privacidad sin desbordamiento horizontal a 360 px en Chromium, sin teselas del mapa. Faltan comparación, recorrido, administración y dispositivos reales. |
| RNF-12 | Parcial | El formulario mantiene los datos que exige RF-22. Si se escribe manualmente la descripción, la interacción supera el total de cuatro. |
| RNF-13 | Implementado | El número acompaña el color en seguridad y hay conteos en la capa de calor. |
| RNF-14 | Implementado | Fallos de proveedores muestran mensajes y permiten usar el mapa y trabajar con incidentes. Se puede marcar el punto manualmente. |
| RNF-15 | Configurable | Escrituras críticas transaccionales y tarea de mantenimiento y copia diaria en el Compose completo. Falta ejecutar y restaurar una copia con PostGIS real. |
| RNF-16 | Parcial | API separada y cachés de rutas y direcciones. En un despliegue multirréplica se necesita una caché compartida. |
| RNF-17 | Implementado | Parámetros principales en `backend/core/rules.py`; el cálculo se mantiene separado de los adaptadores. |
| RNF-18 | Parcial | Rama Juan, pruebas de regresión y de seguridad, contrato OpenAPI y configuración Docker completa. Cobertura medida de `core`: 82 % (PostgreSQL 16, sin migraciones ni pruebas). Falta validar los contenedores y revisar el estilo de código. |

El límite distrital se deriva del [servicio oficial del Mapa de Referencia](https://serviciosgis.catastrobogota.gov.co/arcgis/rest/services/Mapa_Referencia/Mapa_Referencia/MapServer/47). Tiene generalización de 0,0005 grados y se usa para cobertura de la aplicación.
