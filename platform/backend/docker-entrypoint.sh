#!/bin/sh
# Prepare the database, static files, labs and the admin account, then start Gunicorn.
# Any arguments replace the server command (for example: manage.py shell).
set -eu

python manage.py migrate --noinput
python manage.py collectstatic --noinput --verbosity 0
python manage.py sync_labs
python manage.py ensure_admin

if [ "$#" -gt 0 ]; then
    exec "$@"
fi
exec gunicorn config.wsgi:application --config gunicorn.conf.py
