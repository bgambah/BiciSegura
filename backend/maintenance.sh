#!/bin/sh
# Mantenimiento diario: expira reportes, borra el historial vencido y hace una copia de seguridad.
# Solo se conservan copias de pg_dump que terminaron bien, y únicamente las últimas BACKUP_KEEP
# (la política de privacidad declara este plazo: los datos borrados desaparecen de las copias).
KEEP="${BACKUP_KEEP:-7}"
while true; do
    if python manage.py maintain_reports; then
        destination="/backups/bicisegura-$(date -u +%Y%m%dT%H%M%SZ).dump"
        if PGPASSWORD="$DB_PASSWORD" pg_dump --host="$DB_HOST" --port="$DB_PORT" \
            --username="$DB_USER" --format=custom --file="$destination.part" "$DB_NAME"; then
            mv "$destination.part" "$destination"
            # Rotación: borra todo lo que supere las últimas $KEEP copias.
            ls -1t /backups/bicisegura-*.dump 2>/dev/null | tail -n +"$((KEEP + 1))" | while read -r old; do rm -f -- "$old"; done
        else
            rm -f "$destination.part"
            echo "Falló la copia de seguridad de PostgreSQL." >&2
        fi
    fi
    sleep 86400
done
