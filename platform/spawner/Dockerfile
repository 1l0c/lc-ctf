# ctf-spawner: Python service that drives the host's Docker daemon through the docker CLI
# and the Compose plugin (mounted /var/run/docker.sock).
FROM docker:29.1.3-cli AS dockercli
FROM docker/compose-bin:v5.7.0 AS compose

FROM python:3.14-slim

COPY --from=dockercli /usr/local/bin/docker /usr/local/bin/docker
COPY --from=compose /docker-compose /usr/local/libexec/docker/cli-plugins/docker-compose

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY spawner/ spawner/

# The docker CLI writes its config under DOCKER_CONFIG; keep it on the /tmp tmpfs so the root
# filesystem can be read-only.
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HOME=/tmp \
    DOCKER_CONFIG=/tmp/.docker \
    CTF_LABS_DIR=/srv/labs

EXPOSE 9000
HEALTHCHECK --interval=10s --timeout=3s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:9000/healthz', timeout=2)"]
CMD ["python", "-m", "spawner"]
