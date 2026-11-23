#!/bin/sh
# Persiste únicamente copias de pg_dump que hayan terminado correctamente.
while true; do
    if python manage.py maintain_reports; then
        destination="/backups/bicisegura-$(date -u +%Y%m%dT%H%M%SZ).dump"
        if PGPASSWORD="$DB_PASSWORD" pg_dump --host="$DB_HOST" --port="$DB_PORT" \
            --username="$DB_USER" --format=custom --file="$destination.part" "$DB_NAME"; then
            mv "$destination.part" "$destination"
        else
            echo "Falló la copia de seguridad de PostgreSQL." >&2
        fi
    fi
    sleep 86400
done
