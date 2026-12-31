# Model proxy sidecar for the AI labs. Built per lab as image ctf-lab-<slug>-llm-proxy:latest.
# Uses httpx for the upstream call (the same HTTP client the openai SDK uses), so hosted providers
# behind a CDN accept it; the stdlib http.server handles the app-facing side.
FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN pip install httpx==0.28.1

RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --no-create-home \
            --home-dir /nonexistent --shell /usr/sbin/nologin app \
 && mkdir -p /data && chown 10001:10001 /data

COPY proxy.py /app/proxy.py

WORKDIR /app
USER 10001:10001
EXPOSE 9000
VOLUME ["/data"]
ENTRYPOINT ["python", "/app/proxy.py"]
