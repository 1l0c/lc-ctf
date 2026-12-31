# Internal provisioning service for the internal-tools lab. Standard library only.
FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --no-create-home \
            --home-dir /nonexistent --shell /usr/sbin/nologin app

COPY --chmod=0755 entrypoint.sh /srv/entrypoint.sh
COPY --chmod=0644 service.py /srv/service.py

USER 10001:10001
EXPOSE 9000
ENTRYPOINT ["/srv/entrypoint.sh"]
