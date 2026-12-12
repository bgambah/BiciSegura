#!/bin/sh
set -eu
python manage.py collectstatic --noinput --verbosity 0
python manage.py migrate --noinput
python manage.py maintain_reports
python manage.py load_bikeways --bogota --if-empty ||
    echo "No se pudo importar la red de ciclorrutas. Se reintentará en el siguiente inicio." >&2
exec gunicorn bicisegura_api.wsgi:application --bind "0.0.0.0:${PORT:-10000}" --workers 1 --threads 4 --timeout 90
