# Demo lab for the bot's end-to-end test only (not a real lab).
FROM python:3.14-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY --chmod=0644 app.py /srv/app.py
USER 10001:10001
EXPOSE 8000
ENTRYPOINT ["python", "/srv/app.py"]
