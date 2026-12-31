#!/bin/sh
# Shared entrypoint for the Django labs.
#
# 1. Creates the SQLite database under /tmp (the only writable path).
# 2. Runs the lab's `manage.py seed`, which reads CTF_FLAGS and stores each flag.
# 3. Drops CTF_FLAGS from the environment and replaces itself with Gunicorn,
#    so the server process never sees the flags. --preload loads Django once in the
#    master (about 30 MB less per instance), so lab code must not open database
#    connections or threads at import time.
set -eu
cd /app

# One random key per start, shared by both workers. A lab may hard-code its own key in
# settings instead (for example a lab about leaked keys); then this value is ignored.
if [ -z "${DJANGO_SECRET_KEY:-}" ]; then
    DJANGO_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(50))')"
    export DJANGO_SECRET_KEY
fi

python manage.py migrate --noinput --verbosity 0
python manage.py seed
unset CTF_FLAGS

exec gunicorn config.wsgi:application \
    --bind 0.0.0.0:8000 \
    --workers 2 \
    --preload \
    --worker-tmp-dir /tmp \
    --access-logfile - \
    --error-logfile -
