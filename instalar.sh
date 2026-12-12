#!/bin/sh
set -eu
cd "$(dirname "$0")"
if ! docker compose version >/dev/null 2>&1 || ! docker info >/dev/null 2>&1; then
    echo "Instala e inicia Docker con Compose v2." >&2
    exit 1
fi
compose() { docker compose -f docker-compose.yml -f docker-compose.full.yml "$@"; }
compose up --build --wait --wait-timeout 240
compose exec -T api python manage.py load_bikeways --bogota --if-empty ||
    echo "No se pudo importar la red. Ejecuta de nuevo el instalador para reintentar." >&2
echo "BiciSegura disponible en http://localhost:5173"
