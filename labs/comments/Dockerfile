# syntax=docker/dockerfile:1
#
# Comments lab image. Two stages:
#   1) node: build the Nuxt SPA to static files (same stack as the platform frontend).
#   2) python: Django + Gunicorn serving the JSON API and the built SPA from one process.
#
# Built from this lab folder by the spawner's pre-build step:
#   docker compose -f labs/comments/compose.yml build
#
# Files that must never reach the image (lab.toml, solve.py, compose.yml, tests/) are kept out
# by Dockerfile.dockerignore next to this file.

FROM node:22-slim AS spa
ENV NUXT_TELEMETRY_DISABLED=1 \
    npm_config_fund=false \
    npm_config_audit=false \
    npm_config_update_notifier=false
WORKDIR /src
# Install dependencies first (cached unless the manifests change), then build the app.
COPY frontend/package.json frontend/package-lock.json /src/
RUN npm ci
COPY frontend/ /src/
RUN npm run generate


FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_ROOT_USER_ACTION=ignore

RUN pip install Django==6.0.6 gunicorn==23.0.0

RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --no-create-home \
            --home-dir /nonexistent --shell /usr/sbin/nologin app

WORKDIR /app

COPY --chmod=0755 entrypoint.sh /usr/local/bin/lab-entrypoint

# Backend source (owned by root, read-only for the app user).
COPY manage.py /app/
COPY config /app/config
COPY board /app/board

# The built SPA from the node stage.
COPY --from=spa /src/.output/public /app/spa

RUN python -m compileall -q /app/config /app/board

USER 10001:10001
EXPOSE 8000
ENTRYPOINT ["/usr/local/bin/lab-entrypoint"]
