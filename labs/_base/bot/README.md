# Admin bot (shared sidecar for the client-side labs)

A headless Chromium "admin" that logs in to the lab and visits a page a participant points it
at. Built for labs 14 (Comments, stored XSS) and 15 (Profile, state-changing GET), usable by
any lab. Image `ctf-lab-bot:latest`, built from this folder; no lab-specific code inside.

## How it reaches the lab under the participant's origin

Participants use `http://<public host>:<public port>/...` (today `127.0.0.1:20xxx`); inside
Docker the lab is only `app:8000` on a private network. The bot makes the public origin work
inside its container:

- For each visit, `visit.py` starts a tiny HTTP proxy on `127.0.0.1:<random>` and Chromium with
  `--proxy-server` pointing at it and `--proxy-bypass-list=<-loopback>`, so **every** request
  the browser makes (loopback included) goes through the proxy. No DNS is resolved by the
  browser; the proxy receives the full URL.
- The proxy forwards a request only if its `host:port` is the lab's public origin for this
  visit (or an origin the lab opted in to), to `BOT_UPSTREAM` (for example `app.internal:8000`),
  with the `Host` header unchanged, like the platform gateway. Everything else gets a 403 from
  the proxy: other hosts and ports, the app's private name, the bot's own API, `https://` and
  WebSocket tunnels (`CONNECT` is always refused).
- So in the bot, `http://127.0.0.1:20130/x`, `http://ctf.example:20130/x` or
  `http://10.20.30.40:20130/x` is the lab, the page's `location.origin` is that public origin,
  and cookies, `SameSite`, CORS and same-origin rules behave as in the participant's browser.
  This works the same for host names and IP literals, so it does not depend on the public
  host being `127.0.0.1`.
- The bot container itself is on the lab's private network only (internal, host address
  inhibited): it has no route to the host, the LAN, the internet, the team network or the
  gateway, whatever the proxy does.

The lab's public port comes from `CTF_PUBLIC_PORT`. The public host is not passed to labs by
the spawner, so by default any well-formed host name or canonical IPv4 address is accepted
with the right port (it can only ever reach this lab). Set `BOT_PUBLIC_HOSTS` to restrict it.

## Compose snippet

Add the `bot` service, put `app` on the private network with an alias, and declare the
network. Aliases (not service names) are used so the static fallback generator, which renames
services, still works.

```yaml
services:
  app:
    # ... as usual, plus the private network:
    networks:
      team:
        aliases:
          - ${CTF_ALIAS:-app}
      bot:
        aliases:
          - app.internal

  bot:
    build: ../_base/bot
    image: ctf-lab-bot:latest
    environment:
      BOT_PUBLIC_PORT: ${CTF_PUBLIC_PORT:-8000}
      BOT_UPSTREAM: app.internal:8000
      BOT_LOGIN_MODE: form                 # form | cookie | none
      BOT_LOGIN_PATH: /login/
      BOT_LOGIN_FIELDS: '{"username": "admin"}'   # the password comes per visit, see below
      BOT_LOGIN_CHECK_PATH: /api/me        # optional: must return 200 once logged in
    user: "10001:10001"
    read_only: true
    tmpfs:
      - /tmp:size=128m,mode=1777
    mem_limit: 512m
    cpus: 1.0
    pids_limit: 256
    cap_drop: [ALL]
    security_opt: ["no-new-privileges:true"]
    restart: "no"
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=2)"]
      interval: 10s
      timeout: 3s
      retries: 3
      start_period: 15s
      start_interval: 1s
    networks:
      bot:
        aliases:
          - bot.internal

networks:
  team:
    name: ${CTF_NETWORK:-ctf-team-unset}
    external: true
  bot:
    internal: true
    driver_opts:
      com.docker.network.bridge.inhibit_ipv4: "true"
```

Do not give the bot `CTF_FLAGS`, and do not put it on the team network. The app reaches it at
`http://bot.internal:8080`. A working example is `tests/compose.yml` with the demo app in
`tests/demo/app.py`.

## Environment variables

| Variable | Default | Meaning |
|---|---|---|
| `BOT_PUBLIC_PORT` | required | The lab's public port: `${CTF_PUBLIC_PORT:-8000}` |
| `BOT_UPSTREAM` | `app:8000` | Where the public origin is served on the private network (use the alias) |
| `BOT_PUBLIC_HOSTS` | empty = any | Comma-separated host names or IPs accepted as the lab's public host |
| `BOT_DEFAULT_HOST` | first of `BOT_PUBLIC_HOSTS`, else `127.0.0.1` | Host used for a bare `/path` when the app passes no `origin` |
| `BOT_EXTRA_ORIGINS` | empty | Opt-in extra origins, `http://host:port=upstream:port,...` (for example a cross-site "attacker" site served by the app under another host name) |
| `BOT_LOGIN_MODE` | `none` | `form`: open `BOT_LOGIN_PATH`, fill fields by `name`, click `BOT_LOGIN_SUBMIT`. `cookie`: set cookies. `none` |
| `BOT_LOGIN_PATH` | `/login/` | Login page (form mode) |
| `BOT_LOGIN_FIELDS` | `{}` | JSON object `{"<input name>": "<value>"}`; merged with `login` from each visit |
| `BOT_LOGIN_SUBMIT` | `[type=submit]` | CSS selector of the submit button |
| `BOT_LOGIN_CHECK_PATH` | empty | Optional URL fetched after login; the visit fails with "login failed" unless it returns `BOT_LOGIN_CHECK_STATUS` (200) |
| `BOT_LOGIN_COOKIES` | `{}` | Cookie mode: `{"name": "value"}` (or pass `cookies` per visit) |
| `BOT_DWELL_SECONDS` | `5` | Time the bot stays on the page after the `load` event |
| `BOT_VISIT_TIMEOUT` | `30` | Hard limit per visit (browser start, login, visit); the browser's process group is killed after it |
| `BOT_QUEUE_MAX` | `3` | Visits waiting or running at once; more get 429 `queue_full` |
| `BOT_RATE_PER_MINUTE` | `6` | Accepted visits per rolling minute; more get 429 `rate_limited` with `retry_after` |

### The admin credential

The lab generates the admin password at start (in its seed or entrypoint) and keeps it; the bot
never needs it in its environment. The app sends it with each visit request, over the private
network that only the app and the bot share:

```python
requests.post("http://bot.internal:8080/visit", json={
    "url": submitted_url,                 # absolute public URL or a /path
    "origin": request.get_host(),         # "127.0.0.1:20130", for a bare /path
    "login": {"password": ADMIN_PASSWORD},  # merged into BOT_LOGIN_FIELDS
}, timeout=5)
```

For an API that logs in with a token instead, use cookie mode and pass
`"cookies": {"<slug>_session": "<value>"}` (or a list of `{"name", "value", "httpOnly",
"sameSite"}`; defaults `httpOnly: true`, `sameSite: "Lax"`). Make the bot's cookie match
what the real login sets, since lab 14's lesson depends on `HttpOnly`.

## API (port 8080, private network only)

| Method and path | Result |
|---|---|
| `POST /visit` (JSON) | `{"url", "origin"?, "login"?, "cookies"?}` -> 202 `{"id", "state": "queued", "position"}`; 400 `bad_url` (with a short message), 413, 415, 429 `queue_full` / `rate_limited` |
| `GET /status` | `{"state", "reason", "queued", "visits": [Visit]}`, newest first, last 10 |
| `GET /status?id=<n>` | `Visit`, or 404 |
| `GET /healthz` | 200 `ok` |

`Visit = {"id", "url", "state", "reason", "queued_at", "started_at", "finished_at",
"duration_s"}`; times are Unix seconds. `state` is `queued`, `visiting`, `done` or `failed`.
`reason` is one of a fixed set: `waiting`, `the admin is looking at the page`,
`visited (HTTP <code>)`, `login failed`, `page did not load`, `timed out`, `browser error`.

Accepted URLs: `http://` only, the lab's public port, a host as described above (or an exact
`BOT_EXTRA_ORIGINS` origin), no user info, no spaces, control characters or backslashes, at
most 2048 characters; or a bare path starting with `/`. Rejected: `file:`, `javascript:`,
`data:`, `chrome:`, `about:`, `view-source:`, `https:`, `ftp:`, other ports, `//host`,
`user@host`, non-canonical IPs such as `127.1` or `0x7f000001`. Refused URLs create no visit
and do not count towards the rate limit.

## Showing the status

Proxy `GET /status` (or `/status?id=`) through the app, for example `GET /api/bot-status`,
and show "queued", "the admin is looking at the page", "visited" or "failed: <reason>" next to
the report form; poll every second or two while the state is `queued` or `visiting`.

- `visits[].url` is the participant's input: render it as text (`{{ }}` in Vue, autoescaped
  in Django), never with `v-html` or `|safe`, or the status itself becomes a second XSS.
- The status deliberately carries no page content, console output or blocked-request
  details, so it cannot be used to read data out of the admin's session; the lab's intended
  channel (for lab 14, posting a comment as the admin) stays the only one. Details of every
  visit (timing, blocked origins, console messages) are in the bot's container log for the
  facilitator.

## What a payload can and cannot do

Can:
- Run JavaScript in the admin's logged-in session on the lab's public origin (`location.origin`
  is what the participant sees), call the lab's API with relative URLs or absolute URLs on that
  origin, read responses (same origin), and post data back (for example as a comment).
- Trigger GET requests with the admin's cookie by being visited (`/promote?user=x` as the
  submitted URL, or `<img src>` / links / `location =` on a same-origin page).
- Cross-site behaviour (only with an opted-in extra origin): top-level GET navigations carry
  `SameSite=Lax` cookies, sub-resource requests (`<img>`, `fetch`) do not, as in a real browser.

Cannot:
- Reach anything but the lab's origin: no other host or port, no internet, no other team, no
  `https://`, no WebSocket, no request to the bot's own API. There is no exfiltration to a
  participant-controlled server; data must go back through the lab itself.
- Read the session cookie when the lab sets it `HttpOnly`.
- Keep the browser busy: one visit at a time, `BOT_DWELL_SECONDS` after load, the whole visit
  killed after `BOT_VISIT_TIMEOUT`, and a fresh browser profile per visit (nothing persists
  between visits). Busy loops, memory bombs and popup bombs were tested.
- Open popups or new windows: `window.open`, `target=_blank` and the like fail
  (`--block-new-web-contents`, because a page opening 100 to 200 windows reached the memory
  limit in testing). Navigate the same window (`location = ...`) or submit a form in it.
- `alert()` / `confirm()` are dismissed automatically; nobody sees them. Use a request to the
  lab to prove execution.
- `<script>` inserted through `innerHTML` / `v-html` does not run (browser rule); use event
  handlers such as `<img src=x onerror=...>`.
- Downloads and service workers are disabled.

## Limits and resources

Indicative figures (they vary by machine), measured with Chromium headless shell 156.0.8078.4
(Playwright 1.64.1), limits as in the snippet (512 MB, 1 CPU, 256 pids, 128 MB `/tmp`):

| | |
|---|---|
| Idle (only the API server) | 16 to 23 MB, 4 processes/threads |
| One normal visit | peak about 210 MB, 95 pids |
| Worst case in the test (memory bomb, busy loop, popups) | peak 320 MB, 107 pids, no OOM kill |
| Visit time | browser start 0.3 s, form login 0.7 s, page + 5 s dwell, about 6.1 s in the bot and 6.9 s from queued to done |
| A page that never finishes loading | fails after the 10 s navigation timeout ("page did not load"), about 12 s |
| Three queued visits | about 21 s end to end |

The app containers use 256 MB; the bot needs 512 MB because one Chromium (browser, renderer,
network and GPU-less utility processes) peaks around 210 MB and a hostile page can push the
renderer to its V8 limit. Chromium starts dozens of threads, so `pids_limit: 128` is too low.
The visit process sets its own `oom_score_adj` to 1000, so if memory ever runs out the kernel
kills the browser, not the API server.

## Chromium sandbox

The bot runs Chromium with `--no-sandbox` (Playwright's `chromium_sandbox=False`). Chromium's
sandbox needs user namespaces (or a setuid helper); in a container with all capabilities
dropped, `no-new-privileges` and Docker's default seccomp profile it fails to start with "No
usable sandbox!" (checked). Enabling it would need a custom seccomp profile or extra privileges,
which weaken the container more than the sandbox protects it. Why this is acceptable here: the
container is the boundary. A renderer exploit (needing a Chromium bug) would give code
execution as uid 10001 in a read-only container with no capabilities, no flag and no
credentials other than the current visit's admin password, and with network access only to the
lab's own app. That would still break the "no code execution" rule, so keep the image's
Chromium recent: rebuild with a newer pinned Playwright before each event.

## Build and test

```sh
docker compose -f labs/<slug>/compose.yml build      # builds ctf-lab-bot:latest too
python3 labs/_base/bot/tests/test_bot.py             # about 4 minutes, team 9130, port 20130
```

The image is about 0.9 GB (Chromium headless shell, its system libraries and the Playwright
driver) and needs no network at run time. Upgrading: change `playwright==` in the Dockerfile
(it pins the browser build) and rerun the test.
