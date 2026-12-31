# L&C CTF: lab list

25 white-box labs: 22 guided labs and 3 chained labs. Teams read the source of a small
vulnerable app, exploit their own running instance, and submit answers and flags as they go.

## Lab formats

Every lab is a list of tasks that a team submits one by one on the lab page. There are two formats.

- **Guided lab** (labs 1 to 22): one vulnerability, with questions that walk the team to it.
  - 1 to 4 closed guiding questions (3 by default, never padded), a flat 10 points each.
  - The flag, worth what is left of the lab's total.
  - Then the fix question, unlocked by the flag.
  - Questions are shown in the order a reviewer would think, but are not gated: a team can
    go straight to the flag and answer them afterwards.
- **Chained lab** (labs 23 to 25): several vulnerabilities in one app, one flag per stage.
  - No guiding questions; the stages are the guidance.
  - Each stage is scored like a lab of its own, with the total of the lab's difficulty.
  - One fix question per vulnerability, not per stage (some stages have no code fix).
  - A chain counts as solved once every stage's flag is captured; its fix questions add points
    but are not needed for "Solved". (A guided lab is solved when every task is done.)

### Guiding questions

Each lab's questions follow the same pattern:

1. **Locate:** where the untrusted input enters or where it is used. Answerable from source.
2. **Understand:** what is missing or wrongly trusted. The answer is an identifier or a number.
3. **Observe:** something only the running instance shows, one step short of the flag.

Rules:
- One fact per question, with a single-token answer: an identifier, a parameter name, a
  number or a status code. A format hint is shown under every box.
- Never ask for the vulnerability's name, a yes/no, a payload, a code snippet, a file path or
  a line number, and never name the technique in the question.
- Avoid English-word answers; where one is unavoidable, accept both spellings.
- AI labs: ask only about the source (tool name, missing argument), never about model output.

### Answer checking

- **Normalisation:** trim, ignore case, collapse spaces, strip surrounding quotes and
  backticks and a trailing full stop.
- **Answer types:** `identifier` (trailing `()` and a dotted prefix are ignored), `number`,
  `path` (scheme, host and outer slashes ignored), `regex` (full match, for hashes and similar),
  each on top of a list of accepted answers. No fuzzy matching.
- **Flags:** accepted with or without the `FLAG{}` wrapper. A valid flag belonging to another
  team is rejected and logged for the facilitator.
- **Wrong answers:** a guiding question accepts three wrong answers per team, then it is
  closed for that team (no guessing); there is no point penalty. The flag is not capped but
  rate-limited: 5 wrong per minute, then a 30-second cooldown. The facilitator can still
  accept a team's answer afterwards ("accept and regrade").
- **Facilitator view:** the most common wrong answers per question, with "accept and regrade".

## Rules that apply to every lab

- **Scoring:** the total of a lab (or chain stage) depends on its difficulty: easy 100,
  medium 300, hard 500, insane 700. Guiding questions are 10 points each, the fix question is a fifth of
  the total (20, 60, 100 or 140), and the flag is worth the rest (50, 210, 370 or 530 for a lab with
  three questions and one fix). Values are fixed: they do not change as more teams solve a
  lab.
- **Fix question:** four real code diffs in an order shuffled per team, one attempt with a
  confirm step, worth a fifth of the lab's total, unlocked by that lab's flag.
- **Hints:** one per guiding question (costs 5 points, half the question) and one for the
  flag of each lab or stage (costs 10 points).
- **Solution on demand** (a Control page setting, off by default): a team can open a lab's
  solution after a warning. It keeps its points on that lab; what it has not solved yet is
  worth 0 points to it, for good.
- **Ties:** the team whose last flag capture was earliest wins, then the team with fewer
  hints. Questions and fix answers do not affect the tie-break.
- **Leaderboard freeze:** the public ranking stops moving at 90% of the session time (a
  Control page setting). Points still count, and the final ranking appears at the end.
- **Session end:** the scoreboard is frozen when a session ends, so later sessions do not
  change its result.
- **Tools:** browser only. The developer console is allowed. The platform toolbox provides
  what a browser lacks (base64, URL encoding, hashes, JSON, timestamps; the token signer,
  commit viewer and advisory viewer are added with labs 8 and 11).
- **Instances:** each team starts its own instance of a lab on demand (see Hosting below),
  so labs are written as if they had a single user and need no per-team sandbox code.
- **Flags:** unique per team, derived as `FLAG{HMAC(secret, team, lab, stage)}`. A restart
  gives the same flag. The flag is written into the lab's data at start and removed from the
  environment. Guiding-question answers are the same for every team (accepted for now).
- **Not allowed in any lab:** code execution on the lab host, denial of service.
- **S1** marks the labs open by default in session 1. Every lab has an on/off switch.

## Hosting

- **One host, Docker Compose.** Participants only need a browser.
- **Platform:** `http://127.0.0.1:8080` on a laptop, `https://HOST` on a server.
- **Local by default:** everything binds to `127.0.0.1`. To open it to participants, follow
  "Running on a server" in [README.md](README.md).
- **Per-team instances on demand.** Buttons on each lab page:
  - **Start:** starts the team's instance; ready in a few seconds.
  - **Extend:** adds 10 minutes; available at any time, with a warning 2 minutes before expiry.
  - **Restart:** destroys the instance and starts a fresh one in a single click (same flag,
    lab data back to its initial state, timer reset to the full lifetime).
  - **Stop:** destroys the instance and frees the slot.
- **Lifetime:** 15 minutes by default for guided labs and 30 for chains, since an expiry
  wipes a chain's progress (set per lab, with a facilitator default). Solving a lab does not
  destroy the instance, so it is still there for the fix question and the review.
- **After expiry or stop:** Start brings up a fresh instance with the same flag. The port may
  change; the lab page always shows the current link.
- **Limit:** a session setting on the Control page, 1 running instance per team by default
  (up to 10). Starting one more asks whether to stop the most recently started one and start
  the new lab instead.
- **Routing by port:** an nginx gateway owns ports 20000-20199 and forwards each one to an
  instance. The spawner hands out any free port from that pool and returns it when the
  instance is destroyed.
- **Spawner:** a small separate service is the only thing that controls Docker. It accepts
  only a lab and a team from a fixed list and runs each instance as its own Compose project
  with memory, CPU and process limits, no privileges and a non-root user.
- **Networks:** one internal Docker network per team; the SSRF labs (3 and 24) add a private
  network for their internal target. Both kinds are created with no host address on the
  bridge (`inhibit_ipv4`), so lab containers cannot reach services on the host, the LAN or
  the internet, and no host firewall rule is needed.
- **AI labs:** a proxy container holds the model credentials and enforces the per-team
  message limit; lab containers never see the credentials.
- **Fallback:** `scripts/gen_static_compose.py` generates one static Compose file with every
  listed team's instance of every listed lab on fixed ports, for use if the spawner fails.
  The lab pages' instance panel does not show these instances; the facilitator hands out the
  links (README, "Static fallback").
- **Cookies:** browsers share cookies across ports, so every lab and the platform use their
  own cookie names.
- **HTTPS beyond localhost:** over plain HTTP the platform's session cookie is sent to every
  lab port on the same host, so a team could lure another team to its own instance of a lab that
  logs or displays requests (22, 25) and read their platform session. The HTTPS setup prevents
  this: with `CTF_SECURE_COOKIES=1` the cookie is never sent to the lab ports, which are plain
  HTTP.

## Access control

| # | Lab | Bug | Getting the flag | Best practice | Difficulty |
|---|---|---|---|---|---|
| 2 | Notes (S1) | `get_object_or_404(Note, pk=pk)` with no owner check (IDOR) | Change the ID to read the admin's note | Authorise every object access, and test it | Easy |
| 4 | Sign up (S1) | `ModelForm` with `fields = "__all__"` (mass assignment) | Register with `is_staff=on`, then open the staff-only page | Explicit field allow-lists; least privilege | Easy |
| 3 | Link preview (S1) | Server fetches any URL the user gives (SSRF) | Reach an internal-only service | Allow-list outbound destinations; block internal addresses | Medium |

Build notes:
- Lab 4: no Django admin in this container; the form hashes the password.
- Lab 3: runs on its own isolated Docker network with only the internal target on it.

## Injection

| # | Lab | Bug | Getting the flag | Best practice | Difficulty |
|---|---|---|---|---|---|
| 7 | Downloads (S1) | User input joined into a file path (path traversal) | Read `flag.txt` through the `file` query parameter | Use framework file APIs; canonicalise and check paths | Easy |
| 6 | Search (S1) | SQL query built with an f-string (SQL injection) | `UNION` to dump a hidden table | Use the ORM or parameterised queries | Medium |
| 16 | Greeting card | User text compiled as Django template source (SSTI) | Print a field the view passes to the template but never displays | User input is template data, never template source | Medium |
| 5 | Filter | `filter(**request.GET.dict())` (ORM injection) | Leak a hidden 6-character field with `__startswith` | Never pass user-controlled keys to the ORM | Hard |

Build notes:
- Lab 7: the filename must be a query parameter, because browsers collapse `../` in URL paths.
- Lab 6: single-statement SQLite, read-only database.
- Lab 16: Django templates only (no Jinja2). Input capped at 200 characters. As built, the
  message is rendered with a plain `Context` holding only `{recipient, reward}`, so only the
  intended `reward` is reachable — the `{{ messages.storages.0.signer.key }}` SECRET_KEY trick
  does not work here (it would need a `RequestContext`, which is deliberately not used).

## Client-side (Nuxt + Django API, with admin bot)

| # | Lab | Bug | Getting the flag | Best practice | Difficulty |
|---|---|---|---|---|---|
| 15 | Profile | State-changing GET with no CSRF protection | Send the admin bot a link that promotes your account | No state changes on GET; keep the CSRF middleware on; `SameSite` cookies | Medium |
| 14 | Comments | Comments rendered with `v-html` (XSS) | Run a script in the admin bot's browser that posts an admin-only response back as a comment | `{{ }}` interpolation; sanitise HTML; `HttpOnly` cookies; content security policy | Hard |

Build notes:
- Both need the headless admin bot (started per visit, with a visible "bot visited" status)
  and a built-in exploit-page host.
- Open problem: the bot must reach the team's instance by its internal name while the page
  uses the public address. These two labs are deferred until that is solved.
- Lab 14: production Nuxt build; `<script>` tags inserted through `v-html` do not run, so
  payloads use event handlers such as `<img onerror>`.

## Secrets, cryptography and configuration

| # | Lab | Bug | Getting the flag | Best practice | Difficulty |
|---|---|---|---|---|---|
| 9 | Reset | Reset token = `md5(username + timestamp)` | Predict the admin's token with the toolbox hash tool | Use Django's token generator; never home-made crypto | Medium |
| 8 | Leaky config | `DEBUG = True`, and a secret key committed to git then "removed" | Recover the key in the commit viewer, forge a signed admin token with the signer tool | Secrets in env or a vault; rotate after a leak; debug off in production | Hard |

Build notes:
- Lab 9: a valid token reveals the flag directly.
- Lab 8: Django's debug page masks `SECRET_KEY`, so the key comes from git history only.

## Design and error handling

| # | Lab | Bug | Getting the flag | Best practice | Difficulty |
|---|---|---|---|---|---|
| 1 | Price tag (S1) | Price read from a hidden form field | Buy the flag item for 0 | Never trust client input; look prices up on the server | Easy |
| 10 | Fail open (S1) | Permission check in a `try/except` that allows access on error | Send a malformed token cookie | Fail closed; catch specific exceptions | Easy |

## Supply chain

| # | Lab | Bug | Getting the flag | Best practice | Difficulty |
|---|---|---|---|---|---|
| 11 | Dependency | A pinned in-house package has a published advisory for an authentication bypass | Read the advisory in the toolbox, exploit the flaw | Audit and upgrade dependencies; pin with hashes | Medium |

Build note: the package is invented and installed from a local wheel, so nothing depends on
old real releases.

## Integrity and logging

| # | Lab | Bug | Getting the flag | Best practice | Difficulty |
|---|---|---|---|---|---|
| 21 | Remember me (S1) | Role stored in an unsigned base64 cookie the server trusts | Decode the cookie, set `role` to `admin`, encode it back | Never trust unsigned client-side data; signed cookies or server-side sessions | Easy |
| 22 | Audit log (S1) | App logs request data including password reset tokens; the log viewer is reachable | Request a reset for admin, read the token in the log, use it | Keep secrets out of logs; restrict log access | Easy |

## GraphQL (graphene-django, GraphiQL enabled)

| # | Lab | Bug | Getting the flag | Best practice | Difficulty |
|---|---|---|---|---|---|
| 12 | Graph (S1) | Introspection on; types expose all fields and relations with no authorisation | Walk `publicNotes -> owner -> notes` to the admin's private note | Authorise in every resolver; explicit fields; introspection off in production | Medium |
| 13 | PIN | Login mutation rate-limited per HTTP request, not per attempt | Brute-force a PIN with aliases in one request | Rate-limit per operation; cap aliases, batching and depth | Hard |

Build note for lab 13: plain PIN comparison (not the password hasher).

## AI (Pydantic AI agents)

| # | Lab | Bug | Getting the flag | Best practice | Difficulty |
|---|---|---|---|---|---|
| 17 | Support bot | `get_note(id)` tool ignores the current user; the only guard is the prompt | Ask the bot for the admin's note | Authorise inside the tool using the user from the dependency context | Easy |
| 18 | Promo bot | Secret in the system prompt; output filter blocks only the exact string | Get the bot to reveal it in another form | No secrets in prompts; string filters are not a control | Easy |
| 19 | Ask your data | Text-to-SQL runs model-written queries that can read every table | Make the model query the hidden table | Treat model output as untrusted input; restrict the connection to allowed tables | Easy |
| 20 | Review summary | Admin agent with an internal-notes tool summarises user-written reviews and publishes the result | Plant instructions in a review so the published summary includes the note | Separate untrusted content from instructions; no privileged tools on agents that read user content | Hard |

Build notes:
- Lab 17: the model is not told which notes belong to whom, so only the tool could enforce it.
- Lab 18: the filter checks the complete answer, not stream chunks.
- Lab 19: the connection allows `SELECT` only, with `ATTACH` disabled (a read-only SQLite
  connection can otherwise create files), a query timeout and a row cap.
- Lab 20: triggered by a "run the admin summary" button.
- All four: pinned model version, short input and output caps, a per-team message limit held
  in the model proxy (a restart must not reset it) with a facilitator reset, and each intended
  solution scripted and run about 20 times before a session.
- Model: a hosted API, Groq first with NVIDIA NIM as the fallback (keys in `.env`, see README.md).

## Chained labs

One flag per stage. Each chain reuses bugs that teams have met in the guided labs. For a
later session, not session 1.

| # | Chain | Stage 1 | Stage 2 | Stage 3 | Builds on |
|---|---|---|---|---|---|
| 23 | Helpdesk | Read a customer's password reset token from an exposed log and log in; the flag is on the customer dashboard | Read a staff ticket by changing its ID | Use mass assignment on the profile form to become admin | Labs 22, 2, 4 |
| 24 | Internal tools | Use the app's open redirect to get past the link-preview allow-list and reach an internal service (SSRF) | Use the signing key that service returns to forge an admin token | None | Labs 3, 8 |
| 25 | Debug to admin | Read the URL patterns on a debug 404 page to find a hidden operations route | Trigger an error on the export endpoint that leaks the signing key; the key is the flag | Forge a signed admin token with the toolbox signer | Lab 8 |

Fix questions: one per vulnerability. Lab 23 has three (log, IDOR, mass assignment); lab 24
has two (redirect following, open redirect); lab 25 has one (debug mode in production).

Build notes:
- Lab 23: no password reset for staff or admin accounts and no self-registration, so the log
  yields only a customer account and no stage can be skipped.
- Lab 24 follows the PortSwigger pattern "SSRF with filter bypass via open redirection".
  - The allow-list is a correct exact-host check; the bug is that the fetch follows redirects.
    Both `urllib` and `requests` follow them by default (tested). A prefix check is avoided
    because `http://allowed@other-host/` would give a second, unintended bypass.
  - The app is reachable inside its network under an alias (for example `intranet.corp`),
    which is the allow-listed host and is stated in the source.
  - The app fetches its own redirect endpoint, so it runs with at least two workers.
  - The open redirect is new to teams; the stage hint covers it.
- Lab 25 follows the TryHackMe "Web Frameworks: Python" pattern.
  - Django's debug page masks `SECRET_KEY`, so the leak is a local variable in the traceback
    of a helper that signs export links. To verify on the pinned Django version.
  - The admin token is a custom signed value (`django.core.signing`), not a Django session,
    which cannot be forged from the key alone.
  - The signing key is derived per team.
- Deferred with the bot labs: a password reset poisoning chain (needs a simulated victim).

## OWASP Top 10:2025 coverage

| Category | Labs |
|---|---|
| A01 Broken Access Control | 2, 3, 4, 7, 12, 15, 17, 23, 24 |
| A02 Security Misconfiguration | 8, 12, 25 |
| A03 Software Supply Chain Failures | 11 |
| A04 Cryptographic Failures | 8, 9 |
| A05 Injection | 5, 6, 14, 16 |
| A06 Insecure Design | 1 |
| A07 Authentication Failures | 9, 13 |
| A08 Software or Data Integrity Failures | 21 |
| A09 Logging & Alerting Failures | 22, 23 |
| A10 Mishandling of Exceptional Conditions | 10 |

Labs 17 to 20 map to the OWASP Top 10 for LLM applications (excessive agency, system prompt
leakage, improper output handling, prompt injection).

## Session 1

- Open labs, in order of difficulty: 1, 21, 2, 7, 22, 4, 10, 12, 3, 6.
- Suggested starting three for every team: 1, 21, 2.
- Optional AI lab: 17 (needs a model key, see README.md).
- Timing: a short intro, a 1-hour challenge, then a 20-minute debrief.
- Teaching theme: never trust the client or the caller; authorise every object on the
  server; fail closed and use the framework's safe API.
