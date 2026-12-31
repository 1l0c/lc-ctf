# How to write a lab

Copy `labs/price-tag/` as your starting point; it is the reference lab. The binding rules are
in [docs/contracts.md](../../docs/contracts.md) ("lab.toml", "Lab container contract") and
[labs.md](../../labs.md) ("Guiding questions", "Answer checking").

## What is in `_base/`

| File | Purpose |
|---|---|
| `Dockerfile.django` | Shared image: `python:3.14-slim`, Django 6.0.6, Gunicorn 23.0.0, user `10001:10001` |
| `Dockerfile.django.dockerignore` | Keeps `lab.toml`, `solve.py`, `compose.yml` and `tests/` out of every image. Do not add a per-lab `.dockerignore` (it would be ignored). |
| `entrypoint.sh` | `migrate` into `/tmp`, `manage.py seed`, `unset CTF_FLAGS`, `exec gunicorn` (2 workers, `--preload`, port 8000) |
| `labtest.py` | Helpers for your lab's end-to-end test (start like the spawner, helper container, leak checks, fix checks) |

## Files a lab needs

```
labs/<slug>/
  compose.yml              copy from price-tag, change only the slug in `image:`
  lab.toml                 metadata, questions, fix diffs, solution (never in the image)
  solve.py                 reference exploit, standard library only (never in the image)
  manage.py
  requirements.txt         optional, extra pinned packages only
  config/settings.py urls.py wsgi.py
  <app>/models.py views.py urls.py templates/<app>/... migrations/0001_initial.py
  <app>/management/commands/seed.py
  tests/test_lab.py        plus any helper scripts it mounts (never in the image)
```

## Conventions

- **Settings:** `SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]` (the entrypoint generates a
  random one per start; a lab about leaked keys may hard-code its own instead),
  `DEBUG = False`, `ALLOWED_HOSTS = ["*"]`, SQLite at `os.environ.get("DATABASE_PATH",
  "/tmp/<name>.sqlite3")`. Only install the apps you use; no `staticfiles`, no admin unless
  the lab needs it.
- **Cookies:** `SESSION_COOKIE_NAME = "<slug>_session"` and `CSRF_COOKIE_NAME = "<slug>_csrf"`,
  using the slug as is (hyphens are valid in cookie names; verified with Django 6.0.6).
  Set `MESSAGE_STORAGE = "django.contrib.messages.storage.session.SessionStorage"` so the
  generic `messages` cookie is never set. Every other cookie a lab sets also starts with
  `<slug>_`. Browsers share cookies across ports, so generic names collide between labs.
- **No static files:** put the CSS in a `<style>` block in the base template. No CDN, no
  external fonts (the event may run offline). Neutral styling, no company branding.
- **Seed:** `manage.py seed` reads `CTF_FLAGS` (`{"<stage_key>": "FLAG{...}"}`), deletes and
  recreates all lab data, and stores each flag where the lab needs it (a database row, or a
  file under `/tmp`). It must fail with a `CommandError` when a flag is missing. Never print
  the flag. Keep the seed out of `source` in `lab.toml` unless a question needs it.
- **Health:** `GET /healthz` returns 200 `ok` (in `config/urls.py`). The Compose healthcheck
  uses Python's `urllib`, since the slim image has no curl.
- **Import time:** with `--preload`, no database queries, connections or threads at module
  import time.
- **Only the intended bug:** no code execution, no way to read files or the environment, no
  debug pages, no admin. The flag is only in the database (or a `/tmp` file the app never
  serves) and on the page the exploit reaches. Keep everything else boring and correct.
- **Realistic code:** write it like a normal small Django project; the bug should look like
  something a developer would ship, not a puzzle. Avoid comments that point at the bug.
- **Fix diffs:** unified diffs with paths `a/<path>` and `b/<path>` relative to the lab folder
  (applied with `patch -p1`). Context blank lines start with a single space; keep that when
  editing. The test checks that every diff applies, the correct one blocks the exploit and
  the wrong ones do not. Make wrong options plausible (client-side checks, read-only fields,
  partial validation), and avoid making the correct one obviously the biggest.
- **Questions:** locate, understand, observe; single-token answers; at least one answer
  must come from the running instance (for example a seeded value not in `source`).

## Build, run standalone, test

```sh
# Build (compose interpolation has defaults, so no env vars are needed to build)
docker compose -f labs/<slug>/compose.yml build

# Run like the spawner (the network must exist first)
docker network create --internal ctf-team-9001
CTF_FLAGS='{"main":"FLAG{0123456789abcdef0123456789abcdef}"}' CTF_TEAM_ID=9001 \
CTF_NETWORK=ctf-team-9001 CTF_ALIAS=p20017 CTF_PUBLIC_PORT=20017 \
  docker compose -p ctf-<slug>-t9001 -f labs/<slug>/compose.yml up -d --no-build --wait

# Reach it from a throwaway container on the same network (the lab publishes no ports)
docker run --rm --network ctf-team-9001 -v "$PWD/labs/<slug>:/lab:ro" \
  --entrypoint python ctf-lab-<slug>:latest /lab/solve.py http://p20017:8000

# Tear down
CTF_NETWORK=ctf-team-9001 docker compose -p ctf-<slug>-t9001 -f labs/<slug>/compose.yml down
docker network rm ctf-team-9001
```

To click through it in a browser, publish a temporary port bound to localhost in the range
20190-20199, for example
`docker run --rm -d --name ctf-<slug>-manual -p 127.0.0.1:20190:8000 --read-only --tmpfs /tmp -e CTF_FLAGS='{"main":"FLAG{0}"}' ctf-lab-<slug>:latest`,
and remove it afterwards.

Full test (standard library, needs Docker and `patch`; about 20 seconds):

```sh
python3 labs/<slug>/tests/test_lab.py
```

Copy `labs/price-tag/tests/` and change the lab-specific parts: `probe.py` (what a normal
visitor sees, run in a helper container), `fixcheck.py` (exploit attempts against a patched
copy of the source, run in the lab image with Django's test client) and the observed values
passed to `labtest.check_answers`. The test must end with no `ctf-<slug>` containers or
`ctf-team-9001` network left.
