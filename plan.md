# L&C CTF: platform plan

The platform for the secure coding "learn and challenge" sessions. The labs themselves, the
scoring rules and the hosting design for lab instances are specified in [labs.md](labs.md).

Status: the platform, all 25 labs, the dry-run script and the static Compose fallback are built.
How to run it: [README.md](README.md).

## Goal

- A CTF-style platform for an introductory secure coding session: a short intro, a
  1-hour challenge and a 20-minute debrief, for small teams of 2 to 3 people.
- Reusable for later sessions with more labs (25 are built, 10 open in session 1).
- Built on a common Django and Nuxt stack, so it is easy to maintain.

## Stack

| Layer | Choice |
|---|---|
| Backend | Python 3.14, Django 6.0.6, `graphene_django` 2.16.0, Gunicorn, WhiteNoise, SQLite |
| Frontend | Nuxt 4.6 (`ssr: false`), Vue 3.5, TypeScript, Vuetify 3 (`vuetify-nuxt-module`), MDI icons, Sass |
| API calls | Axios with `gql-tag`, one service file per feature, types from `graphql-codegen` |
| Code highlighting | Prism |
| State | Vue composables only (no Vuex or Pinia) |
| Login | `HttpOnly` session cookie with CSRF protection |
| Backend quality | Ruff (target `py314`), pytest 8.4 with `pytest-django`, `pytest-mock`, `pytest-cov` |
| Frontend quality | ESLint 9 with Prettier, Vitest with `@vue/test-utils` and `happy-dom` |
| AI labs | `pydantic_ai` 1.102.0 |
| Deployment | Docker Compose |

Design choices:

- **Login:** a session cookie, not an API token kept in the browser. Participants will attack
  the platform with fresh XSS knowledge, and scripts cannot read an `HttpOnly` cookie.
- **Database:** SQLite, to keep the deployment to one machine. PostgreSQL is a settings change.
- **State:** no store library; the app is small.
- **Translations:** all text behind translation keys, English only for now.

## Interface

| Element | Rule |
|---|---|
| Colours | Cyan `#0081ba` as the accent; slate text (`#0f172a`, `#334155`, `#64748b`) on white and `#f8fafc`; no low-contrast grey text |
| Spacing | The 4 and 8 point scale throughout |
| Typography | Quicksand and Fira Code, bundled locally so the platform works offline |
| App bar | 56px, flat, bottom border: logo, session countdown, team name and score |
| Navigation | Left drawer with category headers; the active item gets the 4px cyan bar and the `#e0f2fe` tint |
| Cards | White, 1px `#e2e8f0` border, 12px radius, 16px padding: lab tiles and the instance panel |
| Metric cards | 32px bold numbers for score, rank, labs solved and time left |
| Pills | Difficulty uses the severity colours (easy sky blue, medium amber, hard orange); solved uses the emerald "Done" badge |
| Tables | One header and row style, used for the leaderboard |
| Route matching | Segment-safe checks for the active navigation item |
| Tests | Vitest tests for mounting, reactivity and route matching |

There is a light theme only, so the projector leaderboard is light as well.

## Pages

| Page | Route | Content |
|---|---|---|
| Join | `/join` | Join a team with a code (shown first), or switch to creating a team (gets a join code) |
| Labs | `/` | Tiles by category with format (guided or chained), difficulty pill, live value, solve count and the team's progress |
| Lab | `/labs/<slug>` | Description, source browser, instance panel, task list, hint, and the teams that solved it in solve order |
| Leaderboard | `/leaderboard` | Ranking table, with a projector view (`?projector=1`). Lab values are shown on the lab tiles and lab pages instead |
| Toolbox | `/toolbox/<tool>` | A dropdown in the drawer with one page per tool (`/toolbox` lists them): Base64, URL encoding, hashes (MD5, SHA-1, SHA-256), JSON formatter, timestamps. The token signer, commit viewer and advisory viewer come with the labs that need them (8, 11) |
| Control (facilitator) | `/control/<section>` | A dropdown in the drawer with one page per section (session, labs, teams, instances, answers, flags). Session start (now, or scheduled for a date and time so teams see a countdown and it starts by itself), pause, extend (add minutes to a running or paused session), end and reset; lab on/off switches; default instance lifetime; delete a team; running instances; common wrong answers with "accept and regrade"; copied flags; reveal solutions |

Lab page details:

- **Instance panel:** Start, Extend (+10 minutes), Restart and Stop, with the team's current
  link and a countdown. Restart has a 10-second cooldown.
- **Task list:** each task shows its type, its points and whether it is done.
  - Guided lab: the guiding questions, the flag, then the fix question (locked until the flag).
  - Chained lab: one block per stage with its flag and hint, and one fix question per vulnerability.
- **Answer boxes:** a format hint under each (for example "a function name, no parentheses"),
  and the rate-limit cooldown when it applies.
- **Fix question:** a "one attempt" warning and a confirm step.

## Backend

### Data model

| Model | Holds |
|---|---|
| Team | Name, join code |
| Lab | Title, category, format (guided or chained), enabled, description, source files, instance lifetime |
| Stage | One per guided lab, several per chain; the unit that has a dynamic value |
| Task | Belongs to a stage: type (question, flag, fix), prompt, answer type, accepted answers, points, format hint |
| Completion | Team + task, with the time |
| Attempt | Wrong answers, for rate limiting, the one-attempt rule on fix questions and the facilitator's wrong-answer view |
| Hint taken | Team + stage |
| Instance | Team + lab, port, state, expiry time |
| Event | Session state, timer, default lifetimes, frozen scoreboard |

### Logic

Scoring, flag derivation, answer checking and the instance lifecycle live in plain Python
modules, separate from the GraphQL layer, each with its own tests.

- **Scoring:** a stage's total depends on the lab's difficulty (easy 100, medium 300, hard
  500, insane 700): guiding questions 10 each, a correct fix a fifth of the total, and the flag the rest.
  Values are fixed, with no decay. A hint costs 5 on a question and 10 on a flag. Ties break on the
  earliest last flag capture, then on fewer hints. The public
  ranking stops at 90% of the session time (configurable), and the final result is stored when a session ends.
- **Flags:** `FLAG{HMAC(secret, team, lab, stage)}`, unique per team and stable across
  restarts. Validation recomputes the flag; a valid flag from another team is rejected and logged.
- **Answer checking:** normalisation plus answer types (`identifier`, `number`, `path`,
  `regex`) over a list of accepted answers. A guiding question closes for a team after three wrong
  answers; the flag is rate-limited to 5 wrong per minute, then a 30-second cooldown.

### GraphQL schema

- **Queries:** labs, a lab's page, the leaderboard, the team and its instances, the session state.
- **Mutations:** create or join a team, submit an answer, take a hint, and start, extend,
  restart and stop an instance. Facilitator mutations for the Control page.
- **Protections:** a permission check in every resolver; hand-written query depth and alias
  limits (Graphene 2 has none built in); introspection off outside development; rate limits
  on answers; `django-axes` on the facilitator login.

### Lab definitions

Each lab is a folder under `labs/` with its source and a `lab.toml`: title, category, format,
files to show, and its stages with their tasks, accepted answers, hints, fix options and
solution text. The backend loads these at start, so adding a lab means adding a folder.

## Lab instances

Specified in [labs.md](labs.md) under Hosting. In short:

- Each team starts its own instance of a lab on demand. The facilitator sets how many instances a team may run at once (1 by
  default, up to 10); starting one more offers to stop the most recently started one.
- Lifetime 15 minutes for guided labs and 30 for chains, extendable by 10 minutes.
- A spawner service is the only component that controls Docker. It accepts start, stop,
  restart and extend for a team and lab from a fixed list, and runs each instance as its own
  Compose project with memory, CPU and process limits, no privileges and a non-root user.
- An nginx gateway owns ports 20000-20199; the spawner assigns any free port per instance.
- One internal Docker network per team.

## Deployment

### Containers

| Container | Contents | Port |
|---|---|---|
| `web` | nginx with the built Nuxt files; forwards `/graphql`, `/api/`, `/admin/` and `/static/` to the backend (image and config in `platform/web/`) | `127.0.0.1:8080` |
| `backend` | Django with Gunicorn, SQLite in a volume | Internal only |
| `spawner` | Starts and stops lab instances; has access to Docker | Internal only |
| `gateway` | nginx that forwards each lab port to an instance | `127.0.0.1:20000-20199` |
| Lab instances | Started on demand from pre-built images | Reached through the gateway |
| `llm-proxy` | Holds the model credentials for the AI labs (one next to each AI lab instance) | Internal only |

The frontend is compiled to static files while the `web` image is built, so no Node process
runs in production.

### Steps

1. **Set up once and build:** `python3 scripts/setup.py --build` writes `.env` with the Django
   key, the flag secret, the spawner token and the facilitator password, then builds the
   platform images (`docker compose build`) and every lab image
   (`docker compose -f labs/<slug>/compose.yml build`, which `docker compose build` does not do).
2. **Start:** `docker compose up -d --wait`. The backend applies migrations and loads the lab
   definitions as it starts.
3. **Check:** `python3 scripts/smoke.py` (platform, one lab, isolation), then
   `python3 scripts/dry_run.py` (every enabled lab solved by two test teams).
4. **Update:** rebuild the changed image and run `docker compose up -d --wait` again. Scores
   are kept.
5. **Stop:** `python3 scripts/down.py` (removes lab instances first; a plain
   `docker compose down` leaves them running). `--delete-data` also wipes scores and teams.
6. **If the spawner fails during a session:** `scripts/gen_static_compose.py` (README, "Static
   fallback").

### Development

- **Backend:** `manage.py runserver`, tests with pytest.
- **Frontend:** `npm run dev` with hot reload, pointed at the local backend.
- **Schema:** the contract is `platform/schema.graphql`; the backend exports what it serves to
  `platform/backend/schema.generated.graphql` (a test checks the two are compatible), and
  `npm run codegen` regenerates the TypeScript types from the contract.

### Stages

| Stage | What changes |
|---|---|
| Local (default) | One machine, bound to `127.0.0.1`, no firewall changes |
| Local network | Bind address changed to the local network, a reserved IP, and a test from a participant device. No host firewall rule is needed for lab containers: their networks have no host address |
| Server | The same Compose project and SQLite on a server, with HTTPS (`compose.tls.yaml`). Steps in README.md, "Running on a server" |
| Larger event | A host name with a trusted certificate, and PostgreSQL |

Use HTTPS as soon as participants connect: Secure cookies keep the platform's session cookie
away from the lab ports (see Hosting in labs.md).
