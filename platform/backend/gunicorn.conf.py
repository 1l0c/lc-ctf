"""Gunicorn settings for the backend container.

SQLite has one writer at a time, so a few processes with threads fit better than many
processes: 2 workers x 4 threads serve 8 requests at once, enough for about 30 participants,
and a thread blocked on a slow spawner call (instance start, up to CTF_SPAWNER_START_TIMEOUT)
does not block the others. The timeout is above the spawner's start timeout.
"""

import os

bind = "0.0.0.0:8000"
worker_class = "gthread"
workers = int(os.environ.get("GUNICORN_WORKERS", "2"))
threads = int(os.environ.get("GUNICORN_THREADS", "4"))
timeout = int(os.environ.get("GUNICORN_TIMEOUT", "90"))
graceful_timeout = 30
keepalive = 5
accesslog = "-"
errorlog = "-"
# Request size limits stay at Gunicorn's defaults; Django caps bodies at 512 KB.
limit_request_line = 8190
