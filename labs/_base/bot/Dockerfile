# syntax=docker/dockerfile:1
#
# Shared headless "admin bot" sidecar for the client-side labs. See README.md next to this file.
# A lab adds it as a second service:  build: ../_base/bot   image: ctf-lab-bot:latest
#
# Everything is installed at build time; the container needs no network at run time.

FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_ROOT_USER_ACTION=ignore \
    PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers \
    PLAYWRIGHT_SKIP_BROWSER_GC=1 \
    HOME=/tmp

# Playwright pins the browser build: 1.64.1 ships one exact Chromium headless shell.
# --only-shell installs the headless shell (no full browser UI), --with-deps its system libraries.
RUN pip install playwright==1.64.1 \
 && apt-get update \
 && apt-get install -y --no-install-recommends tini \
 && python -m playwright install --with-deps --only-shell chromium \
 && rm -rf /var/lib/apt/lists/* /var/cache/apt/* /tmp/* /opt/pw-browsers/ffmpeg-* \
 && chmod -R a+rX /opt/pw-browsers

RUN groupadd --system --gid 10001 bot \
 && useradd --system --uid 10001 --gid bot --no-create-home \
            --home-dir /nonexistent --shell /usr/sbin/nologin bot

# Owned by root, read-only for the bot user.
COPY server.py visit.py proxy.py /srv/bot/
RUN chmod 0755 /srv/bot && chmod 0644 /srv/bot/*.py && python -m compileall -q /srv/bot

USER 10001:10001
WORKDIR /tmp
EXPOSE 8080
# tini reaps the browser's processes after a visit is killed on timeout.
ENTRYPOINT ["/usr/bin/tini", "--", "python", "/srv/bot/server.py"]
