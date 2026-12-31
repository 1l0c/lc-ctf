# CTF platform frontend

Nuxt 4 single-page app (`ssr: false`) for the L&C CTF: the Join, Labs, Lab,
Leaderboard, Toolbox and Control (facilitator) pages and the app shell (app bar and navigation
drawer). It has a light theme only and
talks to the backend through the GraphQL contract in `../schema.graphql`.

Stack: Nuxt ^4.6, Vue ^3.5, Vuetify ^3.12 (`vuetify-nuxt-module`), MDI icons, Sass,
`@nuxtjs/i18n` (English), axios + `gql-tag`, Prism, markdown-it + DOMPurify, Vitest.
Fonts (Quicksand, Fira Code) and icons are bundled locally, so the build works offline.

## Setup

```sh
cd platform/frontend
npm install          # also runs `nuxi prepare`
```

Node 22 is what this was built and tested with.

## Development

```sh
npm run dev:mock     # http://127.0.0.1:3100 with the built-in mock API (no backend needed)
npm run dev          # http://127.0.0.1:3100, proxied to the Django dev server
```

**With the backend** (`npm run dev`): `/graphql`, `/api`, `/admin` and `/static/admin` are
proxied to `http://127.0.0.1:8000` (override with `CTF_DEV_BACKEND=http://host:port`). The
original `Host` header is kept, so Django's CSRF origin check sees `127.0.0.1:3100` on both sides
and needs no extra settings.

**With the mock** (`npm run dev:mock`, or `NUXT_PUBLIC_MOCK_API=1 npm run dev`): an axios adapter
(`app/mock/`) answers `GET /api/csrf/` and every query and mutation the app sends, with state
(teams, answers, hints, fix attempts, rate limits, instances with a 3-second start-up, the
10-second restart cooldown, the instance limit). State lives in `sessionStorage`, so a reload
keeps your team. The mock exists only in `nuxi dev`: the plugin checks `import.meta.dev`, so the
module is not in `nuxi build` or `nuxi generate` output.

The mock also serves the leaderboard (six seeded teams, including a hostile `<img …>` name and a
40-character name, plus yours) and the facilitator's `control` data: seeded instances of other
teams, common wrong answers (including a `<script>` answer), copied flags, and every staff mutation
with its state change (session start/pause/resume/end/reset, lab switches and presets, solution
reveal, default lifetime, delete team, accept answer with regrade, stop instance). Without staff,
`control` is null with a `not_staff` error, as the backend does.

Mock answers: price tag questions are `price`, `buy`, `50`; other labs use `<slug>_view`
(underscores), `q`, `404`. Flags are `FLAG{mock-<slug>-<stage>}` (for example
`FLAG{mock-price-tag-main}`). Join code `DEMO42` joins an existing team. Demo controls in the
browser console:

```js
__ctfMock.setEvent('PENDING') // also RUNNING, PAUSED, ENDED
__ctfMock.setStaff(true) // shows the Control item
__ctfMock.revealSolutions()
__ctfMock.flags() // every accepted flag
__ctfMock.reset()
```

Demo of the new pages (after creating a team on `/join`):

- **Leaderboard:** open `/leaderboard`; capture `FLAG{mock-price-tag-main}` on the price tag lab to
  see your row move. "Projector view" (or `/leaderboard?projector=1`) hides the app bar and
  drawer and enlarges everything. `__ctfMock.setEvent('ENDED')` shows the frozen banner.
- **Toolbox:** open the Toolbox dropdown in the drawer, or `/toolbox/<tool>`; everything runs in the browser.
- **Control:** `/control` first shows the "Sign in as facilitator" state; run
  `__ctfMock.setStaff(true)` and reload for the full page. Accepting `show_note` after typing it
  as a wrong answer on the notes lab regrades your own attempt.

## GraphQL types

```sh
npm run codegen      # ../schema.graphql -> app/graphql/types.ts
```

Run it whenever `platform/schema.graphql` changes. `tests/schema.test.ts` validates every
document in `app/services/` against that schema and checks the depth (8) and alias (30) limits,
so a contract change that breaks a query fails the tests.

## Quality

```sh
npm run lint         # ESLint 9 (Vue, TypeScript, vue-i18n rules) + Prettier check
npm run lint:fix
npm run test         # Vitest (happy-dom; sanitiser tests run in jsdom)
npm run typecheck    # vue-tsc through nuxi typecheck
```

The i18n lint rules fail on raw text in templates, missing keys and unused keys. Messages live
in `i18n/messages/en.json`.

## Build

```sh
npm run generate     # static files in .output/public
```

The output is a static SPA. The server (nginx in the `web` image) must serve `200.html` (or
`index.html`) for unknown paths so that deep links such as `/labs/price-tag` work, for example
`try_files $uri $uri/ /200.html;`, and forward `/graphql`, `/api` and `/admin` to the backend.

## Layout

```
app/
  app.vue                 v-app, shell polling of event + viewer
  layouts/                default (app bar + drawer), minimal (app bar only, used by /join)
  middleware/team.global  no team -> /join; meta.staffOnly pages -> staff only
  layouts/projector       no app bar or drawer, for /leaderboard?projector=1
  pages/                  index (Labs), join, labs/[slug], leaderboard, toolbox, control
  components/
    layout/               AppBar, NavDrawer, SessionTimer, ConnectionAlert
    labs/                 LabTile, MetricCard
    lab/                  InstancePanel, StageBlock, AnswerTask, FixTask, HintButton, SourceBrowser
    leaderboard/          LeaderboardBoard (polling, projector), LeaderboardTable, LabValues
    toolbox/              ToolboxGrid (links to the tool pages), one component per tool
    control/              ControlPanel (polling, actions, confirmations), SessionCard, LabsTable,
                          TeamsTable, InstancesTable, WrongAnswersTable, ForeignFlagsTable, StaffSignIn
    common/               pills, EmptyState, ConfirmDialog, SectionHeader, CopyButton, MarkdownView,
                          CodeView, DiffView
  composables/            useSession, usePolling, useCountdown, useInstanceControl, useLabPage
  services/               api.ts (axios, CSRF, gqlRequest), one service per feature, fragments.ts
  utils/                  routeMatch, navigation, markdown, sanitize, highlight, diff, time, url,
                          clipboard
  utils/toolbox/          registry (tool list, extension point), base64, urlcodec, hash, json, timestamp
  mock/                   dev-only mock API
  graphql/types.ts        generated
i18n/                     en messages (messages/en.json), locale loader (locales/en.ts)
tests/                    Vitest
```

## Conventions

- **State:** composables only, no store. `useSession()` holds the viewer and event (polled by
  `app.vue` every 5 s); pages poll their own data with `usePolling()` (paused while the tab is
  hidden). Countdowns tick locally with `useCountdown()` and resync on every poll.
- **API:** add documents to the feature's service with `gql-tag`; import the services with
  `useServices()` (tests install fakes with `setServices()`). Mutations return
  `{ ok, error, message }`: show `message`, fall back to a translated text keyed by `error`.
- **XSS:** render user data with `{{ }}` only. The two `v-html` uses (`MarkdownView`, `CodeView`)
  go through DOMPurify; `vue/no-v-html` is an error elsewhere. Links to instances go through
  `safeHttpUrl()`.
- **Style:** tokens are CSS variables in `app/assets/styles/main.scss` (`.ctf-card`, `.pill--*`,
  `.metric-*`, `.category-header`). Main actions are `variant="elevated"` with `color="accent"`
  or `"success"`; secondary actions are `variant="outlined"`.
- **Imports:** components and composables import what they use explicitly (`vue`, `vue-i18n`,
  `vue-router`), so they mount in Vitest without Nuxt.

## Leaderboard, Toolbox and Control pages

- **Leaderboard** (`/leaderboard`): the `leaderboard` query every 5 s. Ranking table (rank, team,
  score, flags, fixes, hints, last flag time) in the server's order, with the viewer's row tinted
  and marked; a frozen banner; lab values per stage. Projector mode is `?projector=1` (toggle
  button on the page): the page uses `definePageMeta({ layout: false })` and picks the `default`
  or `projector` layout itself.
- **Toolbox** (`/toolbox`): Base64 (UTF-8, URL-safe, missing padding), URL encoding, MD5/SHA-1/
  SHA-256, JSON formatter, Unix timestamps. Hashes are plain TypeScript (no `crypto.subtle`, which
  is missing on plain-http origins and has no MD5), tested against RFC/FIPS vectors and
  `node:crypto`. New tools go in `utils/toolbox/registry.ts` (URL key plus a camelCase i18n key).
- **Django signer** (`/toolbox/django-signer`): `django.core.signing.dumps()`/`loads()` in
  `utils/toolbox/djangoSigner.ts` (Python-compatible JSON, HMAC-SHA256, base62 timestamp), tested
  byte for byte against `tests/fixtures/django-signing-vectors.json`, generated with the real
  Django by `../backend/.venv/bin/python tests/fixtures/django_signing_vectors.py`.
- **Commit viewer / advisory viewer** (`/toolbox/commit-viewer`, `/toolbox/advisory-viewer`,
  `?lab=<slug>` preselects): `Lab.commits` / `Lab.advisories` from lab.toml; the lab page links to
  them when the lab has any. The mock ships samples on `helpdesk` and `remember-me`.
- **Control** (`/control`): the `control` query every 5 s and every staff mutation. End asks for
  confirmation, Reset needs the word `RESET` typed, Delete team and Accept answer confirm with the
  value shown as text. Errors show the server's `message`, then `control.errors.<code>`, then a
  generic text. Non-staff viewers (null `control` or a `not_staff` error, also from a mutation)
  get a "Sign in as facilitator" state linking to `/admin/login/?next=/control`. The team
  middleware no longer redirects `staffOnly` pages: they handle non-staff themselves, so a
  facilitator without a team can reach the sign-in link.
- **Copy buttons** use `utils/clipboard.ts`, which falls back to `execCommand('copy')` because
  `navigator.clipboard` does not exist on plain-http origins other than localhost.
