# L&C CTF

A CTF platform for secure coding sessions: teams read the source of small vulnerable apps,
exploit their own instance of each lab, and answer questions and fix questions on the
platform. Design: [plan.md](plan.md) (platform) and [labs.md](labs.md) (labs, scoring,
hosting). Interfaces between components: [docs/contracts.md](docs/contracts.md).

Everything runs on one machine with Docker Compose and binds to `127.0.0.1` by default. To host
it for participants, see [Running on a server](#running-on-a-server-https).

| Container | Role | Address |
|---|---|---|
| `ctf-web` | nginx: the web app, forwards the API and Django admin | http://127.0.0.1:8080 |
| `ctf-backend` | Django API, SQLite in the volume `ctf-backend-data` | internal |
| `ctf-spawner` | Starts and stops lab instances (only component with Docker access) | internal |
| `ctf-gateway` | Forwards each lab port to one team's instance | 127.0.0.1:20000-20199 |
| `ctf-<lab>-t<team>-*` | Lab instances, started on demand per team | through the gateway |

## Prerequisites

- Docker Engine with the Compose plugin (tested with Docker 29.1 and Compose 5.7).
- Python 3.11 or newer on the host, for the scripts (standard library only).
- Free host ports 8080 and 20000-20199.
- Internet access for the first build only (base images, Python and npm packages). The
  running platform and labs need no internet, except the four AI labs, which call a model
  provider.

## First-time setup

```sh
python3 scripts/setup.py --build
```

This writes `.env` with random secrets (mode 600; an existing `.env` is never overwritten),
builds the four platform images and every lab image (`labs/<slug>/compose.yml`), and prints
the facilitator login: user `admin`, password `CTF_ADMIN_PASSWORD` from `.env`. Settings
are documented in [.env.example](.env.example).

The four AI labs (`support-bot`, `promo-bot`, `ask-your-data`, `review-summary`) need a model
key: set `GROQ_API_KEY`, `NVIDIA_API_KEY` or both in `.env`. Groq is used first and NVIDIA is the
fallback. The other 21 labs need no key.

A fresh database has only the ten session-1 labs switched on. Switch on the others on the
Control page (Labs, preset **All**).

After changing code, rebuild with the same command (or `docker compose build` for the
platform and `docker compose -f labs/<slug>/compose.yml build` for one lab), then start again.

## Start

```sh
docker compose up -d --wait
```

Returns when every service is healthy (a few seconds). The backend applies
migrations, loads the labs from `labs/*/lab.toml` and updates the admin password at every
start, so a restart keeps teams and scores.

## Test a lab as facilitator

Sign in as `admin` and open any lab (the titles in Control, Labs are links). Without a team you
get a test instance: it works before the session starts and for labs that are switched off, up
to 3 at once, and is listed as "Facilitator test" in Control, Instances. Its flag shows that the
exploit works but is worth nothing to a team. In a team, you follow the team rules instead.

## Check before a session

```sh
python3 scripts/smoke.py
```

Runs about 70 checks over real HTTP and exits non-zero on any failure: the web app, CSRF,
facilitator login, team creation, starting the price-tag lab and reaching it through the
gateway, solving it with `labs/price-tag/solve.py`, flags, questions, the fix question,
hints, extend/restart/stop, the instance limit, the leaderboard score, a few Control
actions, and that a lab container cannot reach other teams, the platform, the host or the
internet. It deletes its two test teams at the end and leaves the session in the state it
found it (a session that was not started is reset to "not started"). If the session is
paused or ended, it refuses to run unless you pass `--reset`, which wipes all results.

For a full dry run of every enabled lab (about 95 seconds for the ten session-1 labs):

```sh
python3 scripts/dry_run.py                 # every enabled lab
python3 scripts/dry_run.py --labs notes,graph --keep-session
```

It logs in as the facilitator, starts the session if it is not running, creates two test
teams and, for each lab, starts an instance, waits until the gateway serves it, runs the lab's
`solve.py`, submits the flag, answers every guiding question and the fix question, checks the
points, and stops the instance. The second team solves every other lab and takes one hint, so
hint costs are exercised; the script then checks both teams' leaderboard totals
against its own calculation and that one team's flag is refused for the other. It deletes its
teams and puts the session back as it found it (`--keep-session` leaves a session it started
running). A PAUSED or ENDED session is refused unless you pass `--reset`, which wipes all
results. It prints PASS or FAIL per lab and exits non-zero on any failure. With real teams
already scoring in a running session, its expected scores can be off if they solve labs
during the run.

Team creation is limited to 30 per hour per client address, and all browsers on this machine
count as one address, so do not run the smoke test more than about ten times an hour.

## Run a session

1. Open http://127.0.0.1:8080/admin/ and log in as `admin`, then open
   http://127.0.0.1:8080/control (or open `/control` directly and use its sign-in button).
2. Control page:
   - **Session:** enter the length (minutes, hours, days or years, or "No limit") and Start; Pause, Resume and End as needed.
     The session also ends by itself when its timer runs out. Ending freezes the scoreboard.
     **Remove time limit** keeps a running session open until you end it; **Set time limit**
     puts a limit back. A session without a limit has no leaderboard freeze.
     **Extend** adds time to a running or paused session and reopens an ended one with its
     results kept. A session can only be started once; Reset (type `RESET` to confirm) wipes all answers,
     flags and hints and returns to "not started". Teams, lab switches and settings are kept.
     While the session is not running (not started, paused or ended) teams cannot submit
     answers or start instances; Pause, End and Reset do not stop instances that are already
     running (they expire on their own, or stop them in the instances table).
   - **Leaderboard freeze:** the ranking stops moving at 90% of the session time (54 minutes
     into an hour), so nobody knows who wins until the end. Teams keep scoring and still see
     their own points; the final ranking appears when the session ends. Change the
     percentage or switch it off here. The team scores on the Control page stay live, so do
     not show that page to the room.
   - **Labs:** a switch per lab, presets (all, none), and a switch to reveal each
     lab's solution to teams. **Teams can open solutions** (off by default) adds a "Show
     solution" button to each lab: after a warning, the team sees the solution, keeps
     its points, and can't earn any more on that lab. Teams can create a second team to
     read a solution for free, so leave it off when the ranking matters.
   - **Instances per team:** how many labs a team can run at once (1 by default, up to 10).
   - **Instance lifetime:** the default for labs without their own; the session-1 labs set
     15 minutes in their `lab.toml`.
   - **Teams**, **running instances** (stop one), **common wrong answers** (accept and
     regrade) and **copied flags** (a team that submitted another team's flag).
3. Teams open http://127.0.0.1:8080 (they are sent to `/join`), create a team (or join one
   with its code) and start labs from the lab pages (`/labs/<slug>`). Before the session
   starts, teams see no labs. To give them a countdown, use **Schedule start** on the
   Control page (pick the start date and time): the session then starts by itself at zero.
4. The leaderboard is at http://127.0.0.1:8080/leaderboard (projector view:
   `/leaderboard?projector=1`). The toolbox is a dropdown in the left menu, with one page per
   tool (`/toolbox/<tool>`).

## Stop

```sh
python3 scripts/down.py
```

Removes every lab instance and team network first (`docker compose exec spawner python -m
spawner cleanup`), then runs `docker compose down`. Data is kept. Do not use a plain
`docker compose down`: it leaves lab instances running.

## Reset everything

- Results only (keep teams): Reset on the Control page.
- All data (teams, results, settings): `python3 scripts/down.py --delete-data`, then start
  again. This deletes the volume `ctf-backend-data`.
- New secrets: stop with `--delete-data`, delete `.env`, run `python3 scripts/setup.py`.
  Changing `CTF_FLAG_SECRET` alone makes every flag teams already hold invalid.

## Where data lives

- Teams, results and settings: SQLite in the Docker volume `ctf-backend-data`
  (`/data/db.sqlite3` in `ctf-backend`). A consistent copy while the platform runs (the
  database uses a write-ahead log, so do not copy the file directly):

  ```sh
  docker compose exec backend python -c "import sqlite3; d = sqlite3.connect('/data/backup.sqlite3'); sqlite3.connect('/data/db.sqlite3').backup(d); d.close()"
  docker compose cp backend:/data/backup.sqlite3 ./backup.sqlite3
  ```
- Secrets: `.env` in this folder.
- Lab instances keep no data: a restart gives a fresh lab with the same flag.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| Lab pages load but Start says the instance service is not reachable; instances show as stopped | The spawner is down. Running instances stay reachable. `docker compose up -d --wait spawner`; the instances reappear on the lab pages. Logs: `docker compose logs spawner` |
| Lab link answers "502 ... no lab instance is running on this port" | The instance expired or was stopped. Start it again on the lab page (the port may change), or Restart it |
| All lab links fail after the gateway was recreated (for example by `docker compose up -d` after a rebuild) | The spawner re-attaches the gateway to team networks within 20 seconds. A plain `docker restart ctf-gateway` keeps them |
| The backend was restarted | Teams stay logged in, scores and running instances are kept; the API is back within about 5 seconds |
| Facilitator login is refused with "too many attempts" | django-axes locks a user name and address for 15 minutes after 5 failures. Wait, or run `docker compose exec backend python manage.py axes_reset` |
| `docker compose up` fails with "CTF_... is not set" | `.env` is missing: run `python3 scripts/setup.py` |
| `scripts/down.py` says the clean-up failed | The platform is left running; check `docker compose logs spawner`, then run it again |
| The spawner cannot start instances at all during a session | Use the static fallback below |
| A smoke check fails with "the solution is revealed" | A lab's solution is still revealed from an earlier session; switch it off on the Control page |

Container status: `docker compose ps`. Logs: `docker compose logs -f <service>`.

## Static fallback (spawner not working)

`scripts/gen_static_compose.py` writes one Compose file that runs every listed team's instance
of every listed lab at once, on fixed ports, with the flags the platform expects (derived from
`CTF_FLAG_SECRET` in `.env`, like the backend does). Team ids are the ids in the Control
page's Teams table.

```sh
python3 scripts/gen_static_compose.py --teams 3,4,7 --labs session1   # or --count 6, --labs price-tag,notes
docker compose stop spawner gateway                  # the fallback takes over the lab ports
docker compose -f static-compose.json up -d --wait
# afterwards
docker compose -f static-compose.json down && docker compose up -d --wait
```

It also writes `static-ports.txt`, the table of links to hand out (team, lab, URL). Limits:

- The instance panel on the lab pages does not know about these instances: Start, Extend,
  Restart and Stop answer that the instance service is not reachable and no link is shown.
  Teams use the links from `static-ports.txt`. Flags, questions, fixes, hints and the
  leaderboard work as usual.
- Every instance runs for the whole session (no expiry, no instance limit); about 60 MB of
  memory each. A team cannot reset its own instance; the facilitator can with
  `docker compose -f static-compose.json restart <lab>-t<team>-app` (same flag, fresh data).
- `static-compose.json` contains every flag (mode 600); do not share it.
- Networks: one internal network per team with no host address, in the pool the gateway
  refuses requests from, so teams stay isolated as with the spawner.

## Running on a server (HTTPS)

By default everything binds to `127.0.0.1`. On a server, `compose.tls.yaml` serves the platform
over HTTPS on port 443 and redirects port 80 to it. Lab instances stay on
`http://<host>:20000-20199`.

**1. Prepare the server.** A machine with 2 CPUs, 8 GB of memory, some swap and about
50 GB of disk is enough to start with; use more for many teams. The steps are for Ubuntu 24.04.
Install Docker Engine and the Compose plugin
([Docker's guide](https://docs.docker.com/engine/install/ubuntu/)) and make sure your user can
run `docker`. In the provider's firewall (on AWS, the security group) allow:

| Port (TCP) | From | For |
|---|---|---|
| 22 | your address only | SSH |
| 80, 443 | participants | the platform |
| 20000-20199 | participants | lab instances |

The labs are vulnerable on purpose: allow only the participants' network if you can, and stop
the server after the event.

**2. Copy the project** to the server. Only committed files are sent:

```sh
git archive HEAD | ssh USER@HOST 'mkdir -p lc-ctf && tar -x -C lc-ctf'
```

**3. Create the secrets and build**, in `lc-ctf` on the server. Do this before editing `.env`:
the script never changes an existing `.env`, so one written by hand would have no secrets.

```sh
python3 scripts/setup.py --build
```

**4. Create a certificate** in `certs/` (self-signed here; replace `HOST_IP` with the server's
public address). The key must belong to uid 101, the nginx user inside the `web` container:

```sh
mkdir -p certs
openssl req -x509 -newkey rsa:2048 -nodes -days 365 \
  -keyout certs/key.pem -out certs/cert.pem \
  -subj "/CN=HOST_IP" -addext "subjectAltName=IP:HOST_IP"
sudo chown 101:101 certs/key.pem && sudo chmod 400 certs/key.pem
```

**5. Change these settings in `.env`** (add the ones that are not there; keep the secrets):

```
COMPOSE_FILE=compose.yaml:compose.tls.yaml
CTF_BIND_ADDR=0.0.0.0
CTF_WEB_PORT=80
CTF_PUBLIC_HOST=HOST_IP
CTF_CSRF_TRUSTED_ORIGINS=https://HOST_IP
CTF_SECURE_COOKIES=1
```

Add the model keys too if you use the AI labs (see "First-time setup").

**6. Start:** `docker compose up -d --wait`, then open `https://HOST_IP` from another device,
start a lab and open its link.

With a self-signed certificate every browser shows a warning once and the participant has to
accept it. With Secure cookies the platform's session cookie is not sent to the lab ports,
which are plain HTTP. If the server's address changes (on AWS, after a stop and start without
an Elastic IP), update `CTF_PUBLIC_HOST` and `CTF_CSRF_TRUSTED_ORIGINS`, create a new
certificate and run `docker compose up -d --wait` again.

### Update a running server

Do this while no session is running. Teams and results are kept.

1. Back up the database (see "Where data lives").
2. Send the project again with the command from step 2. It does not touch `.env` or `certs/`.
3. `python3 scripts/setup.py --build`, then `docker compose up -d --wait`.

## License

Free to use, change and share under the [MIT License](LICENSE). Third-party files in
`labs/*/vendor/` keep their own licenses.

The labs are vulnerable on purpose. Use them for training only and never deploy their code in a
real product.
