#!/bin/sh
set -eu
: "${DATABASE_URL:?Link PostgreSQL to the web service before starting the tracker.}"
: "${DJANGO_SECRET_KEY:?Add a private DJANGO_SECRET_KEY to the web service.}"
case "$DATABASE_URL" in
    postgres://*|postgresql://*) ;;
    *) echo "DATABASE_URL must refer to PostgreSQL." >&2; exit 1 ;;
esac
python manage.py migrate --noinput
exec gunicorn --bind "0.0.0.0:${PORT:-8080}" --workers 1 --threads 3 \
    --no-control-socket --graceful-timeout 20 --access-logfile - config.wsgi:application
