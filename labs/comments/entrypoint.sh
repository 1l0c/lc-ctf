#!/bin/sh
# Entrypoint for the Comments lab (Django JSON API + the built Nuxt SPA, one Gunicorn server).
#
# 1. Creates the SQLite database under /tmp (the only writable path).
# 2. Seeds the thread and stores the flag (manage.py seed reads CTF_FLAGS).
# 3. Drops CTF_FLAGS from the environment, then replaces itself with Gunicorn, so the server
#    process never sees the flag. The flag lives only in the database, readable by the
#    moderators-only API for an authenticated admin session.
set -eu
cd /app

if [ -z "${DJANGO_SECRET_KEY:-}" ]; then
    DJANGO_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(50))')"
    export DJANGO_SECRET_KEY
fi

# The moderator (admin bot) password is generated per start and kept only in the server's
# environment; the app sends it to the bot over the private network with each visit request.
# It is not the flag and gives no access without the HttpOnly admin session it creates.
if [ -z "${COMMENTS_ADMIN_PASSWORD:-}" ]; then
    COMMENTS_ADMIN_PASSWORD="$(python -c 'import secrets; print(secrets.token_urlsafe(24))')"
    export COMMENTS_ADMIN_PASSWORD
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
