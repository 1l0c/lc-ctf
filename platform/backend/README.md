# CTF platform backend

Django 6.0.6 on Python 3.14 with SQLite. This folder holds the models, the plain-Python
service layer and the GraphQL API on top of it (graphene_django 2.16.0, `ctf/graphql/`).
Contracts: `../../docs/contracts.md`, target schema: `../schema.graphql`; the schema the backend
actually serves is exported to `schema.generated.graphql`.

## Set up

```sh
cd platform/backend
uv venv --python 3.14
uv pip install --python .venv/bin/python -r tests/test_requirements.txt   # includes requirements.txt
```

## Run tests and lint

```sh
.venv/bin/pytest                      # uses config.settings_test (in-memory DB, tests/fixtures/labs)
.venv/bin/pytest --cov=ctf
.venv/bin/ruff check . && .venv/bin/ruff format --check .
```

## Run locally

```sh
export CTF_DJANGO_SECRET_KEY=... CTF_FLAG_SECRET=... CTF_ADMIN_PASSWORD=...
export CTF_DB_PATH=/tmp/ctf.sqlite3 LABS_DIR=$PWD/tests/fixtures/labs   # optional
.venv/bin/python manage.py migrate
.venv/bin/python manage.py sync_labs      # load labs/<slug>/lab.toml; fails without changes on a bad file
.venv/bin/python manage.py ensure_admin   # create or update the "admin" superuser
.venv/bin/python manage.py runserver
```

Production start order: `migrate`, `collectstatic --noinput`, `sync_labs`, `ensure_admin`, then
`gunicorn config.wsgi -c gunicorn.conf.py` (this is what `docker-entrypoint.sh` does).

Export the schema after changing it (a test fails until the file matches):

```sh
.venv/bin/python manage.py print_schema --settings=config.settings_test --out schema.generated.graphql
```

## Environment

| Variable | Default | Meaning |
|---|---|---|
| `CTF_DJANGO_SECRET_KEY` | required unless `CTF_DEBUG=1` | Django secret key |
| `CTF_FLAG_SECRET` | required unless `CTF_DEBUG=1` | Flag HMAC secret (flag functions refuse to run without it) |
| `CTF_SPAWNER_TOKEN`, `CTF_SPAWNER_URL` | `""`, `http://spawner:9000` | Spawner API token and base URL |
| `CTF_SPAWNER_TIMEOUT` | `5` | Seconds for quick spawner calls (list, extend) |
| `CTF_SPAWNER_START_TIMEOUT` | `60` | Seconds for start, restart and stop (`compose up --wait` / `down`) |
| `CTF_LOCK_DIR` | `$TMPDIR/ctf-locks` | Per-team lock files that serialise instance starts across workers |
| `CTF_ADMIN_PASSWORD` | | Used by `ensure_admin` |
| `CTF_PUBLIC_HOST` | | Added to `ALLOWED_HOSTS`; host of instance URLs (`http://<host>:<port>`). Unset: the request's host without its port |
| `CTF_DEBUG` | off | `1` enables `DEBUG`, GraphiQL on `GET /graphql` and introspection |
| `CTF_DB_PATH` | `platform/backend/db.sqlite3` | SQLite file |
| `LABS_DIR` | repo `labs/` | Lab definitions |
| `CTF_ALLOWED_HOSTS`, `CTF_CSRF_TRUSTED_ORIGINS` | | Extra comma-separated values |
| `CTF_PROXY_COUNT` | `0` | Reverse proxies in front (set `1` behind the `web` nginx so django-axes uses `X-Forwarded-For`) |
| `CTF_SECURE_COOKIES` | off | `1` marks cookies `Secure` (HTTPS only) |
| `CTF_STATIC_ROOT` | `staticfiles/` | `collectstatic` target, served by WhiteNoise |
| `GUNICORN_WORKERS`, `GUNICORN_THREADS`, `GUNICORN_TIMEOUT` | `2`, `4`, `90` | Gunicorn (image only; `gunicorn.conf.py`) |

Rate limits are in `settings.CTF_RATE_LIMITS` (count per window, stored in the database so all
workers share them): failed join codes 10 per 10 minutes per session and 30 per 10 minutes per
client address; team creation 5 per hour per session and 30 per hour per address.

## GraphQL API

`POST /graphql` (JSON body, one operation per request) and `GET /api/csrf/`. Code in `ctf/graphql/`:

- `schema.py`: root `Query` and `Mutation`. `types.py`: object types. `mutations.py`: mutations and payloads.
- `context.py`: `RequestContext`, attached to each request: the viewer (team from the session,
  `isStaff` = an active Django staff user logged in through `/admin/`), and per-request caches
  that load stage values, task states, progress and the team's instances once per request.
- `permissions.py`: authorisation that fails closed. Every object type's default resolver is
  `allow(...)`, which only reads listed attributes; anything else (`solution`, `hint`, `why`,
  `correct`, `explanation`, `joinCode`, `options`) needs an explicit resolver that applies the
  visibility rule. Root query resolvers are marked `@public` or `@staff_only`; mutations subclass
  `CtfMutation` and must declare `permission = PUBLIC | TEAM | STAFF` (a class without one fails
  to import). Tests walk the schema to check all of this.
- `limits.py`: checked on the parsed document before execution: depth 8, 30 aliases per request
  (counted over the whole document and per fragment use), a budget against fragment fan-out,
  20 000 characters, no `__schema`/`__type` unless `CTF_DEBUG=1`.
- `view.py`: POST + `application/json` only; batched (array) bodies are rejected; CSRF enforced
  by Django (header `X-CSRFToken`, cookie `ctf_platform_csrf`); resolver exceptions are logged
  and returned as "Internal server error."; expected failures are payloads (`ok`, `error`, `message`).

Session: `createTeam`/`joinTeam` store the team id and join code in the session and rotate the
session key; a session whose team was deleted (or whose code changed) has no team. `TeamPayload.error` codes:
`name_taken`, `bad_name`, `bad_code`, `rate_limited`, `already_in_team` (call `leaveTeam` first).
The implicit flag task has an empty `prompt` and a null `formatHint` (the frontend supplies the
text). `tests/test_frontend_documents.py` extracts every query and mutation from
`../frontend/app/services/*.ts` and runs them against this backend.

Instances (`ctf/services/instances.py`, `ctf/services/spawner_client.py`): the backend enforces
a running event, an enabled lab, the session's limit of running instances per team (`instance_limit`, 1 by default) and a
10-second cooldown per team and lab between start/restart/stop (`cooldown`); extend adds 600
seconds; `extendInstance` returns `not_running` when nothing runs; `restartInstance` with nothing
running starts the lab. Lab pages make one
`GET /instances?team_id=` per request; if the spawner is down they show STOPPED and only Start
reports `spawner_error`. Spawner messages are never passed through.

## Docker image

```sh
docker build -t ctf-backend:latest .
docker run -d --name ctf-backend -p 127.0.0.1:8100:8000 \
  -e CTF_DJANGO_SECRET_KEY=... -e CTF_FLAG_SECRET=... -e CTF_ADMIN_PASSWORD=... \
  -e CTF_SPAWNER_TOKEN=... -e CTF_SPAWNER_URL=http://spawner:9000 -e CTF_PROXY_COUNT=1 \
  -v ctf-backend-data:/data -v /path/to/labs:/labs:ro ctf-backend:latest
```

python:3.14-slim, user `ctf` (uid 10001), Gunicorn gthread on `0.0.0.0:8000` (2 workers x 4
threads: SQLite has one writer, threads keep slow spawner calls from blocking others). The
entrypoint runs `migrate`, `collectstatic`, `sync_labs` and `ensure_admin`, then Gunicorn; extra
arguments replace the server command. Volumes: `/data` (SQLite, `CTF_DB_PATH=/data/db.sqlite3`)
and the labs folder read-only at `/labs` (`LABS_DIR`, needed at run time for the source
browser). Health check: `GET /api/csrf/`.

Behind the `web` nginx: forward `/graphql`, `/api/`, `/admin/` and `/static/` to
`backend:8000` with `proxy_set_header Host $http_host` (keeps the port, so CSRF origin checks
and instance URLs work) and `proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for`, and
set `CTF_PROXY_COUNT=1` so rate limits and django-axes use the real client address. Add the
public origin (for example `http://127.0.0.1:8080`) to `CTF_CSRF_TRUSTED_ORIGINS` if the Host
header the backend sees differs from the browser's origin.

## Layout

- `config/`: settings (`settings.py`, `settings_test.py`), urls, wsgi.
- `ctf/graphql/`: the GraphQL API (above).
- `ctf/models.py`: Team, Lab, Stage, Task, FixOption, Completion, Attempt, HintTaken, Event (singleton), RateLimitHit.
  Instances are not stored: the spawner is the source of truth.
- `ctf/services/`: the service layer below. No request objects; expected failures are returned
  as result dataclasses (`ok`, `error`, `message`, plus fields) that map onto the GraphQL payloads.
- `ctf/management/commands/`: `sync_labs`, `ensure_admin`.
- `tests/fixtures/labs/`: a guided and a chained fixture lab.
- `tests/fake_spawner.py`: an in-memory HTTP spawner implementing the Spawner API, used by the
  end-to-end instance tests; `tests/gql.py`: a GraphQL test client that does CSRF like a browser.

Task keys inside a stage are stable: `q1`..`q4`, `flag`, `fix1`... GraphQL `Task.id` and
`FixOption.id` are the database ids. Enum values are stored lower case (`guided`, `flag`,
`running`); the GraphQL layer upper-cases them.

## Service functions

`event` (`ctf.services.event`)
- `get_event() -> Event`: the singleton; ends the event (and freezes) if its timer ran out.
- `is_running(event=None) -> bool`: answers, hints and instances are allowed.
- `is_frozen(event=None) -> bool`: the public leaderboard no longer moves (frozen near the end, or the session ended).
- `freezes_in_seconds(event=None) -> int | None`, `set_leaderboard_freeze(percent | None) -> Result`: the freeze near the end of a timed session.
- `remaining_seconds(event=None) -> int | None`: None with no timer or before the start; kept while paused.
- `start_event(duration_minutes: int | None) -> EventResult`: PENDING to RUNNING; None means no timer.
- `extend_event(minutes)`, `remove_time_limit() -> EventResult`: add time, reopen an ended session or set a limit; or run until ended by hand.
- `pause_event()`, `resume_event()`, `end_event()`, `reset_event() -> EventResult`: reset wipes completions, attempts and hints, keeps teams and labs.
- `event_action(action: str, duration_minutes=None) -> EventResult`: dispatch for `EventAction`.
- `set_default_lifetime(minutes) -> Result`, `set_decay_override(teams | None) -> Result`.
- `lab_lifetime_minutes(lab, event=None) -> int`: the lab's lifetime, else the event default.

`scoring` (`ctf.services.scoring`)
- `stage_value(solves, teams) -> int`: `max(100, ceil(500 - 400 * (solves / teams) ** 2))`.
- `task_points(kind, value=0) -> int`: 20 for questions, 150 for fixes, `value` for flags.
- `stage_scores(event=None) -> dict[stage_id, StageScore(value, solves)]`: frozen values after the end.
- `leaderboard(event=None) -> Leaderboard(frozen, rows, labs, frozen_at)`: the public one: ranked rows with tie-breaks, stopped at the freeze, the snapshot once ended.
- `live_leaderboard(event=None)`: the same without the freeze; only for staff and a team's own score.
- `team_row(team_id)`, `team_score(team_id) -> int`, `team_rank(team_id) -> int | None`.
- `lab_progress(team_id | None, lab) -> LabProgress(points, tasks_done, tasks_total)`; `labs_progress(team_id, lab_ids)` for many labs at once.
- `snapshot(cutoff) -> dict`: the frozen JSON stored on the event (called by `end_event`).

`submissions` (`ctf.services.submissions`)
- `submit_answer(team, task_id, answer) -> AnswerResult`: QUESTION or FLAG task.
- `submit_fix(team, task_id, option_id) -> AnswerResult`: one attempt, locked until the stage's flag.
- `task_statuses(team | None, tasks) -> dict[task_id, TaskStatus]`, `task_status(team, task)`: done, locked, can_attempt, cooldown_seconds, chosen_option_id (`answered`).
- `fix_options_for_team(task, team_id | None) -> list[FixOption]`: deterministic per-team shuffle.
- `flag_captured(team_id, stage_id) -> bool`, `cooldown_seconds(team_id, task_id) -> int`, `find_task(task_id) -> Task | None`.

`hints` (`ctf.services.hints`)
- `take_hint(team, lab_slug, stage_key) -> HintResult(hint, charged)`: costs 10 once; repeat calls return the hint for free.
- `hint_taken(team_id, stage_id) -> bool`, `find_stage(lab_slug, stage_key) -> Stage | None`.

`teams` (`ctf.services.teams`)
- `create_team(name) -> TeamResult`: unique name (case-insensitive), random 8-character join code.
- `join_team(code) -> TeamResult`: code is case-insensitive; spaces and dashes are ignored.
- `get_team(team_id | None) -> Team | None`, `delete_team(team_id) -> Result` (stop its instances too).

`instances` (`ctf.services.instances`)
- `start_instance(team, slug, host)`, `restart_instance(...)`, `extend_instance(...)`, `stop_instance(team, slug) -> InstanceResult(instance)`.
- `stop_team_instance(slug, team_id) -> Result`, `stop_all_team_instances(team_id) -> bool`, `view(spawned, host) -> InstanceView`.

`spawner_client` (`ctf.services.spawner_client`)
- `SpawnerClient(base_url, token, timeout, start_timeout, transport)`: `list_instances(team_id | None)`, `start`, `extend`, `restart`, `stop`, `healthy`; raises `SpawnerError(code)` with `user_message`.

`ratelimit` (`ctf.services.ratelimit`): `retry_after(limit, key)`, `hit(limit, key)`, `touch(scope, key)`, `last_hit_age(scope, key)`.

`catalog` (`ctf.services.catalog`)
- `visible_labs(is_staff, event=None) -> QuerySet[Lab]`: staff see all; teams see enabled labs once started.
- `solutions.open_solution(team, lab) -> Result`, `solutions.can_open(lab, event)`: a team opens a solution and earns no more points on the lab.
- `get_visible_lab(slug, is_staff) -> Lab | None`, `solution_visible(lab, is_staff) -> bool`.
- `set_lab_enabled(slug, enabled)`, `apply_lab_preset("all" | "none")`, `set_solution_revealed(slug, revealed) -> Result`.

`flags` (`ctf.services.flags`)
- `derive_flag(team_id, lab_slug, stage_key) -> str`, `lab_flags(team_id, lab_slug, stage_keys) -> dict`: the spawner's `flags`.
- `is_valid_flag(submitted, team_id, lab_slug, stage_key) -> bool`: wrapper optional, case-insensitive.
- `find_flag_owner(submitted, team_ids, lab_slug, stage_keys) -> (team_id, stage_key) | None`.

`answers` (`ctf.services.answers`)
- `normalize(text)`, `canonical(answer_type, text)`, `is_correct(answer_type, submitted, accepted) -> bool`.

`labs_loader` (`ctf.services.labs_loader`)
- `parse_lab_toml(path) -> LabSpec`: raises `LabConfigError` naming the file and the field.
  Optional `[[commits]]` and `[[advisories]]` become `LabSpec.commits` / `advisories` (stored on
  `Lab.commits` / `Lab.advisories` as dicts, served as `Lab.commits` / `Lab.advisories` in GraphQL).
- `sync_labs(root=None) -> SyncReport(created, updated, missing)`: all-or-nothing upsert.
- `source_files(lab) -> list[SourceFile(path, content, language)]`, `read_source_file(lab, path) -> SourceFile | None`.

`wrong_answers` (`ctf.services.wrong_answers`)
- `common_wrong_answers(limit=50) -> list[WrongAnswer]`: per question, counted in distinct teams.
- `accept_answer(task_id, answer) -> AcceptResult(regraded)`: adds the answer, awards matching earlier attempts.
- `foreign_flag_attempts(limit=100) -> list[ForeignFlag]`: teams that submitted another team's flag.
