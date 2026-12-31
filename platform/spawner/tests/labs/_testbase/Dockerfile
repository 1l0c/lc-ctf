# Throwaway lab image for the spawner tests only (not a real lab).
FROM python:3.14-alpine
COPY entrypoint.py app.py /app/
USER 10001:10001
ENTRYPOINT ["python", "/app/entrypoint.py"]
