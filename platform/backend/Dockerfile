# CTF platform backend: Django + Gunicorn, SQLite in /data, labs mounted read-only at /labs.
FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN groupadd --system --gid 10001 ctf \
    && useradd --system --uid 10001 --gid ctf --home-dir /app --no-create-home --shell /usr/sbin/nologin ctf

WORKDIR /app
COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY manage.py gunicorn.conf.py docker-entrypoint.sh ./
COPY config ./config
COPY ctf ./ctf
RUN mkdir -p /data /app/staticfiles \
    && chown ctf:ctf /data /app/staticfiles \
    && chmod 0755 /app/docker-entrypoint.sh

ENV CTF_DB_PATH=/data/db.sqlite3 \
    CTF_STATIC_ROOT=/app/staticfiles \
    CTF_LOCK_DIR=/tmp/ctf-locks \
    LABS_DIR=/labs

USER ctf
VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/csrf/', timeout=4)"]

ENTRYPOINT ["/app/docker-entrypoint.sh"]
