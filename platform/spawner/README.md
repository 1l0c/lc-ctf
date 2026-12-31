# ctf-spawner

Small HTTP service (FastAPI + uvicorn, Python 3.14) that starts and stops per-team lab
instances. It implements "Spawner API" in `docs/contracts.md` and is the only platform
component that talks to Docker.

## How it works

- **Labs** are the folders under `CTF_LABS_DIR` whose name matches `[a-z0-9][a-z0-9-]*` and
  that contain `compose.yml` (so `_base` is skipped). Only those slugs and positive integer team
  ids are accepted. Request bodies with unknown fields are rejected, flags must look like
  `FLAG{<32 hex>}` under `[a-z0-9_]` stage keys.
- **Start** (under a per-(lab, team) lock):
  1. If the team's instance of that lab exists, is not expired and its `app` container is
     running, it is returned unchanged (idempotent). A broken or expired leftover is removed.
  2. The team network `ctf-team-<id>` is created if missing: `--internal`, a `/24` from
     `CTF_TEAM_SUBNET_POOL`, and `com.docker.network.bridge.inhibit_ipv4=true` so the host side
     of the bridge has no address and containers cannot reach host services. The gateway
     container is attached to it.
  3. A free port is picked at random from 20000-20199 (ports held by leases and by any
     container alias `p<port>` count as used) and a lease is written (see below).
  4. `docker compose -p ctf-<slug>-t<id> -f <labs>/<slug>/compose.yml up -d --no-build --pull never --wait`
     runs with only `PATH`/`HOME`/`DOCKER_*` and the five contract variables (`CTF_FLAGS`,
     `CTF_TEAM_ID`, `CTF_NETWORK`, `CTF_ALIAS=p<port>`, `CTF_PUBLIC_PORT`) in its environment.
     `CTF_SPAWNER_TOKEN` is never passed on. All commands are argument lists; no shell.
  5. On success the lifetime starts counting from the moment the lab is healthy. On failure the
     project is torn down and `start_failed` is returned.
- **Stop** runs `docker compose -p <project> -f <compose.yml> down -v --remove-orphans --timeout 3`
  (falls back to `down` without the file, then `docker rm -f`), removes the lease, and removes
  the team network when the team has nothing left. Stopping nothing is a no-op.
- **Restart** is stop then start with fresh containers; it reuses the old port when it is still
  free.
- **Extend** adds seconds to the current expiry (capped at 24 h from now).
- **State** lives only in Docker. Each instance has a *lease*: a Docker volume
  `ctf-lease-<slug>-t<id>-<random>` whose labels hold `ctf.lab`, `ctf.team`, `ctf.port`,
  `ctf.expires-at`, `ctf.created-at`, `ctf.project` and `ctf.labs-dir`. Volume labels are
  immutable, so an extension writes a new lease and deletes the old one (if two exist, the later
  expiry wins and the reconcile loop removes the other). Labels could not live on the lab's
  containers because expiry changes and container labels cannot be updated. Instance
  containers are found through Compose's own labels (`com.docker.compose.project` matching
  `ctf-<slug>-t<id>` and a config file under `CTF_LABS_DIR`); nothing else is ever touched.
- **Reconcile loop** (at start and every `CTF_RECONCILE_INTERVAL` s, default 20) removes
  expired instances, containers without a lease (orphans), leases without containers, instances
  whose `app` container stopped, duplicate leases and team networks with no instance; it
  re-attaches the gateway to every team network that is in use (after a gateway recreate).
  Projects with a request in flight are skipped. A restarted spawner therefore picks up
  running instances with their port and expiry unchanged.
- **Concurrency**: one lock per (lab, team), one per team for its network, one for port
  allocation, one for subnet allocation, and at most `CTF_MAX_PARALLEL_STARTS` concurrent
  `compose up`.
- **Auth**: every path except `/healthz` (including unknown paths) needs
  `X-Spawner-Token`, compared with `hmac.compare_digest`.
- **Errors**: `{"error": code, "message": text}` with `bad_request` 400, `unauthorized` 401,
  `unknown_lab` 404, `not_running` 404 (extend), `no_free_port` 503, `start_failed` 500, and
  `internal` 500 for unexpected failures (for example Docker refusing to remove a container).
- `POST /instances/<lab>/<team>/restart` with nothing running simply starts the lab.
- `state` is `running` when the `app` container is running and healthy, otherwise `starting`
  (POST returns only after `--wait`, so it normally says `running`).

## Environment variables

| Variable | Default | Meaning |
|---|---|---|
| `CTF_SPAWNER_TOKEN` | required (16+ chars) | Shared secret for `X-Spawner-Token` |
| `CTF_LABS_DIR` | `/srv/labs` in the image | Folder with one sub-folder per lab |
| `CTF_GATEWAY_CONTAINER` | `ctf-gateway` | Container attached to every team network |
| `CTF_SPAWNER_LISTEN` | `0.0.0.0:9000` | Listen address |
| `CTF_PORT_MIN` / `CTF_PORT_MAX` | `20000` / `20199` | Port pool |
| `CTF_TEAM_SUBNET_POOL` | `10.213.0.0/16` | `/24` per team network; empty = Docker's default pool. Must match the `deny` line in the gateway's nginx.conf |
| `CTF_RECONCILE_INTERVAL` | `20` | Seconds between reconcile runs |
| `CTF_START_TIMEOUT` / `CTF_STOP_TIMEOUT` | `120` / `60` | Seconds for `compose up --wait` / `down` |
| `CTF_MAX_PARALLEL_STARTS` | `4` | Concurrent `compose up` |
| `CTF_LOG_LEVEL` | `INFO` | Python log level |

## Docker socket and labs directory

- The spawner drives the host daemon through the Docker CLI and Compose plugin in its image,
  with the host socket mounted at `/var/run/docker.sock`. It runs as root inside the container
  (socket access) with all capabilities dropped, `no-new-privileges` and a read-only root
  filesystem. The socket is root-equivalent on the host: keep the spawner off every network a
  participant can reach (port 9000 is internal only).
- The repository's `labs/` folder is mounted read-only at `/srv/labs` (`CTF_LABS_DIR`).
  Compose must be able to read each `labs/<slug>/compose.yml` there; build contexts and images
  are not needed inside the container because of `--no-build` (images are built beforehand with
  `docker compose -f labs/<slug>/compose.yml build`). Because the path inside the container
  differs from the host path, lab compose files must not use relative bind mounts (the
  contract has none).
- Keep `CTF_LABS_DIR` stable between deployments: leases and containers are matched to it.

## Run standalone (development)

```sh
cd platform/spawner
uv venv --python 3.14 .venv && uv pip install --python .venv/bin/python -r requirements.txt pytest httpx
# a gateway must be running, for example the one from platform/gateway/README.md
CTF_SPAWNER_TOKEN=dev-token-0123456789 CTF_LABS_DIR=$PWD/../../labs \
CTF_SPAWNER_LISTEN=127.0.0.1:9000 .venv/bin/python -m spawner

curl -s -H 'X-Spawner-Token: dev-token-0123456789' http://127.0.0.1:9000/labs
curl -s -H 'X-Spawner-Token: dev-token-0123456789' -H 'Content-Type: application/json' \
  -d '{"lab":"price-tag","team_id":1,"flags":{"main":"FLAG{00000000000000000000000000000000}"},"lifetime_seconds":900}' \
  http://127.0.0.1:9000/instances
```

`python -m spawner cleanup` removes every instance and team network of this spawner and exits
(use it at the end of an event: `docker compose exec spawner python -m spawner cleanup`, before
`docker compose down`). A plain `docker compose down` of the platform leaves running instances
in place; the next spawner start reaps the expired ones.

## Tests

```sh
.venv/bin/python -m pytest                    # unit tests, Docker mocked (92 tests)
.venv/bin/python -m pytest -m integration -s  # real Docker: needs ports 20000-20179 free
```

The integration tests build and use throwaway labs in `tests/labs/` (`sample-basic`,
`sample-private` with an internal-only second service, `sample-broken` whose healthcheck fails), start
a gateway named `ctf-test-gateway`, run the spawner both as a local process and as the
`ctf-spawner` image, and remove everything they created. They use team ids from 990001.

## Compose service (root compose.yaml)

Give the root project a `ctf` name (`name: ctf` at the top of compose.yaml) so its default
network is `ctf_default`.

```yaml
  spawner:
    build: platform/spawner
    image: ctf-spawner:latest
    container_name: ctf-spawner
    restart: unless-stopped
    environment:
      CTF_SPAWNER_TOKEN: ${CTF_SPAWNER_TOKEN:?CTF_SPAWNER_TOKEN is not set}
      CTF_LABS_DIR: /srv/labs
      CTF_GATEWAY_CONTAINER: ctf-gateway
    volumes:
      - /var/run/docker.sock:/var/run/docker.sock
      - ./labs:/srv/labs:ro
    networks: [default]               # backend reaches it at http://spawner:9000; no ports
    depends_on: [gateway]
    read_only: true
    tmpfs: [/tmp]
    cap_drop: [ALL]
    security_opt: ["no-new-privileges:true"]
```

The backend uses `CTF_SPAWNER_URL=http://spawner:9000` (or whatever name it reads) and the same
`CTF_SPAWNER_TOKEN`. The gateway service is in `platform/gateway/README.md`.
