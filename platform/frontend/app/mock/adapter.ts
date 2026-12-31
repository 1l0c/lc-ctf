// Dev-only mock of the platform API (GET /api/csrf/ and POST /graphql) as an axios adapter.
// Loaded only when `import.meta.dev` and NUXT_PUBLIC_MOCK_API=1 (see plugins/api.ts).
// State lives in sessionStorage so a reload keeps the team; `window.__ctfMock` drives demos.
import type { AxiosAdapter, AxiosResponse, InternalAxiosRequestConfig } from 'axios'
import {
  MOCK_LABS,
  OTHER_INSTANCES,
  OTHER_TEAMS,
  SEED_FOREIGN_FLAGS,
  SEED_WRONG_ANSWERS,
  mockFlag,
  type MockLab,
  type MockStage,
} from './data'

const STORAGE_KEY = 'ctf-mock-state'
const CSRF_TOKEN = 'mock-csrf-token'
const STARTUP_MS = 3000
const RESTART_COOLDOWN_MS = 10_000
const EXTEND_MS = 10 * 60_000
const RATE_WINDOW_MS = 60_000
const RATE_MAX_WRONG = 5
const RATE_COOLDOWN_MS = 30_000

type EventState = 'PENDING' | 'RUNNING' | 'PAUSED' | 'ENDED'

interface MockInstance {
  port: number
  startedAt: number
  expiresAt: number
  restartedAt: number
}

interface MockState {
  isStaff: boolean
  team: { id: number; name: string; joinCode: string } | null
  event: {
    state: EventState
    endsAt: number
    pausedRemaining: number
    /** The session has no timer: it runs until it is ended by hand. */
    noLimit?: boolean
    /** Scheduled start (ms since epoch) while PENDING, with the timer it will use. */
    startsAt?: number | null
    startDurationMinutes?: number | null
    /** Length of the timer without pauses, extensions included. */
    totalMs?: number
    /** When the leaderboard froze, while the session goes on. */
    frozenAt?: number | null
  }
  /** The leaderboard freezes once this share of the timer is used; null: never. */
  freezePercent?: number | null
  /** The rows shown while the leaderboard is frozen. */
  frozenRows?: ReturnType<typeof liveRows>
  done: Record<string, true>
  hints: Record<string, true>
  fixChoice: Record<string, string>
  wrong: Record<string, number[]>
  /** The accepted answer the team typed, per task. */
  given?: Record<string, string>
  /** Wrong answers given per question; a question closes at three. */
  questionTries?: Record<string, number>
  cooldownUntil: Record<string, number>
  instances: Record<string, MockInstance>
  solutionsRevealed: boolean
  // ---- facilitator state (Control and Leaderboard) ----
  /** When each flag task was captured (ms), for the leaderboard's last-flag time. */
  flagAt: Record<string, number>
  labEnabled: Record<string, boolean>
  solutionRevealed: Record<string, boolean>
  /** Teams may open solutions themselves; per lab the viewer's team opened, what it had solved. */
  solutionsOnDemand?: boolean
  solutionOpened?: Record<string, string[]>
  defaultLifetimeMinutes: number
  /** Instances one team may run at once (facilitator setting). */
  maxInstances?: number
  deletedTeams: number[]
  /** Other teams' instances: expiry in ms. */
  otherInstances: { labSlug: string; teamId: number; port: number; expiresAt: number }[]
  /** taskId -> answer as typed (trimmed) -> count, for every team. */
  wrongAnswers: Record<string, Record<string, number>>
  /** Answers the facilitator accepted, normalised. */
  acceptedAnswers: Record<string, string[]>
  /** The viewer's own wrong answers (normalised), so an accepted answer regrades them. */
  viewerWrong: Record<string, string[]>
  foreignFlags: {
    labSlug: string
    stageKey: string
    by: number
    owner: number
    createdAt: number
  }[]
  /** True after a RESET: the seeded teams' results are wiped too. */
  wiped: boolean
  teamCreatedAt: number
  /** Page-load time the seeded relative times are based on. */
  seededAt: number
}

function freshState(): MockState {
  return {
    isStaff: false,
    team: null,
    event: {
      state: 'RUNNING',
      endsAt: Date.now() + 30 * 60_000,
      pausedRemaining: 0,
      totalMs: 60 * 60_000,
    },
    freezePercent: 90,
    done: {},
    hints: {},
    fixChoice: {},
    wrong: {},
    cooldownUntil: {},
    instances: {},
    solutionsRevealed: false,
    flagAt: {},
    labEnabled: Object.fromEntries(MOCK_LABS.map((l) => [l.slug, true])),
    solutionRevealed: {},
    defaultLifetimeMinutes: 15,
    maxInstances: 1,
    deletedTeams: [],
    otherInstances: OTHER_INSTANCES.map((i) => ({
      labSlug: i.labSlug,
      teamId: i.teamId,
      port: i.port,
      expiresAt: Date.now() + i.minutesLeft * 60_000,
    })),
    wrongAnswers: SEED_WRONG_ANSWERS.reduce<Record<string, Record<string, number>>>(
      (acc, [taskId, answer, count]) => {
        acc[taskId] = { ...acc[taskId], [answer]: count }
        return acc
      },
      {},
    ),
    acceptedAnswers: {},
    viewerWrong: {},
    foreignFlags: SEED_FOREIGN_FLAGS.map(([labSlug, stageKey, by, owner, minutesAgo]) => ({
      labSlug,
      stageKey,
      by,
      owner,
      createdAt: Date.now() - minutesAgo * 60_000,
    })),
    wiped: false,
    teamCreatedAt: Date.now(),
    seededAt: Date.now(),
  }
}

function loadState(): MockState {
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY)
    if (raw) return { ...freshState(), ...JSON.parse(raw) }
  } catch {
    // ignore
  }
  return freshState()
}

let state = loadState()
const save = () => {
  try {
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(state))
  } catch {
    // ignore
  }
}

// ---------- ids, scoring ----------

const questionId = (lab: MockLab, stage: MockStage, i: number) => `${lab.slug}:${stage.key}:q${i}`
const flagId = (lab: MockLab, stage: MockStage) => `${lab.slug}:${stage.key}:flag`
const fixId = (lab: MockLab, stage: MockStage, i: number) => `${lab.slug}:${stage.key}:fix${i}`
const optionId = (taskId: string, i: number) => `${taskId}:o${i}`

/** The seeded teams that have not been deleted. */
const otherTeams = () => OTHER_TEAMS.filter((t) => !state.deletedTeams.includes(t.id))
const registeredTeams = () => otherTeams().length + (state.team ? 1 : 0)
const isLabEnabled = (slug: string) => state.labEnabled[slug] !== false
const isSolutionRevealed = (slug: string) =>
  state.solutionsRevealed || !!state.solutionRevealed[slug]
const isSolutionOpened = (slug: string) => !!state.team && !!state.solutionOpened?.[slug]
const isSolutionVisible = (slug: string) => isSolutionRevealed(slug) || isSolutionOpened(slug)
const remainingEventSeconds = () => {
  if (state.event.noLimit && state.event.state !== 'ENDED') return null
  if (state.event.state === 'PAUSED') return Math.round(state.event.pausedRemaining / 1000)
  if (state.event.state !== 'RUNNING') return 0
  return Math.max(0, Math.round((state.event.endsAt - Date.now()) / 1000))
}

/** The team solved this task, and before it opened the lab's solution (when it did). */
const earned = (lab: MockLab, taskId: string) =>
  !!state.done[taskId] &&
  (!isSolutionOpened(lab.slug) || !!state.solutionOpened![lab.slug]!.includes(taskId))
/** Points shown on a task: none when the solution was opened before it was solved. */
const shownPoints = (lab: MockLab, taskId: string, points: number) =>
  isSolutionOpened(lab.slug) && !earned(lab, taskId) ? 0 : points

/** Like the backend: a solve means every task of the stage is done, not the flag alone. */
function stageFinished(lab: MockLab, stage: MockStage): boolean {
  return (
    earned(lab, flagId(lab, stage)) &&
    stage.questions.every((_, i) => earned(lab, questionId(lab, stage, i))) &&
    stage.fixes.every((_, i) => earned(lab, fixId(lab, stage, i)))
  )
}

function stageSolves(lab: MockLab, stage: MockStage): number {
  return (state.wiped ? 0 : stage.seedSolves) + (stageFinished(lab, stage) ? 1 : 0)
}

/** Seeded solvers are the first other teams; the viewer's team comes last, when it solved. */
function stageSolvers(lab: MockLab, stage: MockStage) {
  const seeded = state.wiped ? [] : OTHER_TEAMS.slice(0, stage.seedSolves)
  const solvers = seeded.map((team, i) => ({
    teamId: team.id,
    teamName: team.name,
    solvedAt: new Date(Date.now() - (seeded.length - i) * 4 * 60_000).toISOString(),
    isViewer: false,
  }))
  if (stageFinished(lab, stage) && state.team)
    solvers.push({
      teamId: state.team.id,
      teamName: state.team.name,
      solvedAt: new Date().toISOString(),
      isViewer: true,
    })
  return solvers
}

/** Like the backend: a stage's total follows the lab's difficulty. */
const STAGE_TOTALS: Record<string, number> = { easy: 100, medium: 300, hard: 500, insane: 700 }
const stageTotal = (lab: MockLab) => STAGE_TOTALS[lab.difficulty] ?? 500
/** A correct fix is worth a fifth of its stage's total. */
const fixPoints = (lab: MockLab) => Math.floor(stageTotal(lab) / 5)

/** Questions 10 each, each fix a fifth of the total, the flag is what is left. Fixed. */
function stageValue(lab: MockLab, stage: MockStage): number {
  return Math.max(
    10,
    stageTotal(lab) - 10 * stage.questions.length - fixPoints(lab) * stage.fixes.length,
  )
}

function labPoints(lab: MockLab): number {
  let points = 0
  for (const stage of lab.stages) {
    stage.questions.forEach((_, i) => {
      if (earned(lab, questionId(lab, stage, i))) points += 10
    })
    if (earned(lab, flagId(lab, stage))) points += stageValue(lab, stage)
    stage.fixes.forEach((_, i) => {
      if (earned(lab, fixId(lab, stage, i))) points += fixPoints(lab)
    })
    if (state.hints[`${lab.slug}:${stage.key}`]) points -= 10
  }
  return points
}

const teamScore = () => MOCK_LABS.reduce((sum, lab) => sum + labPoints(lab), 0)

function teamObject() {
  if (!state.team) return null
  const id = state.team.id
  return {
    ...state.team,
    score: teamScore(),
    rank: leaderboardRows().find((row) => row.teamId === id)?.rank ?? null,
  }
}

// ---------- leaderboard ----------

interface Row {
  teamId: number
  teamName: string
  score: number
  flags: number
  fixes: number
  hints: number
  lastFlagAt: number | null
}

function ownRow(): Row | null {
  if (!state.team) return null
  let flags = 0
  let fixes = 0
  let hints = 0
  let lastFlagAt: number | null = null
  for (const lab of MOCK_LABS) {
    for (const stage of lab.stages) {
      const id = flagId(lab, stage)
      if (earned(lab, id)) {
        flags++
        const at = state.flagAt[id] ?? state.seededAt
        lastFlagAt = Math.max(lastFlagAt ?? 0, at)
      }
      stage.fixes.forEach((_, i) => {
        if (earned(lab, fixId(lab, stage, i))) fixes++
      })
      if (state.hints[`${lab.slug}:${stage.key}`]) hints++
    }
  }
  return {
    teamId: state.team.id,
    teamName: state.team.name,
    score: teamScore(),
    flags,
    fixes,
    hints,
    lastFlagAt,
  }
}

/** Score, then the earliest last flag, then fewer hints (labs.md, Ties). */
function liveRows() {
  const rows: Row[] = otherTeams().map((t) => ({
    teamId: t.id,
    teamName: t.name,
    score: state.wiped ? 0 : t.score,
    flags: state.wiped ? 0 : t.flags,
    fixes: state.wiped ? 0 : t.fixes,
    hints: state.wiped ? 0 : t.hints,
    lastFlagAt:
      state.wiped || t.lastFlagMinutesAgo === null
        ? null
        : state.seededAt - t.lastFlagMinutesAgo * 60_000,
  }))
  const own = ownRow()
  if (own) rows.push(own)
  rows.sort(
    (a, b) =>
      b.score - a.score ||
      (a.lastFlagAt ?? Infinity) - (b.lastFlagAt ?? Infinity) ||
      a.hints - b.hints ||
      a.teamId - b.teamId,
  )
  return rows.map((row, i) => ({
    ...row,
    rank: i + 1,
    lastFlagAt: row.lastFlagAt === null ? null : new Date(row.lastFlagAt).toISOString(),
    isViewer: row.teamId === state.team?.id,
  }))
}

const freezePercent = () => (state.freezePercent === undefined ? 90 : state.freezePercent)

/** Session time (ms) before the freeze point, negative once it has passed; null: no freeze. */
function msToFreeze(): number | null {
  const { state: current, endsAt, pausedRemaining, totalMs } = state.event
  const percent = freezePercent()
  if (percent === null || !totalMs || (current !== 'RUNNING' && current !== 'PAUSED')) return null
  const left = current === 'RUNNING' ? endsAt - Date.now() : pausedRemaining
  return left - (totalMs * (100 - percent)) / 100
}

/** Like the backend: freezes when due, and is live again when the rule no longer applies. */
function applyFreeze() {
  const left = msToFreeze()
  const due = left !== null && left <= 0
  if (due === !!state.event.frozenAt) return
  state.event.frozenAt = due ? Date.now() : null
  state.frozenRows = due ? liveRows() : undefined
  save()
}

/** The public ranking: live, or as it was when it froze. */
function leaderboardRows() {
  applyFreeze()
  return (state.event.frozenAt && state.frozenRows) || liveRows()
}

function leaderboard() {
  const labsVisible = state.event.state !== 'PENDING' || state.isStaff
  return {
    frozen: eventObject().frozen,
    frozenAt: state.event.frozenAt ? new Date(state.event.frozenAt).toISOString() : null,
    rows: leaderboardRows(),
    labs: labsVisible
      ? [...MOCK_LABS]
          .filter((lab) => isLabEnabled(lab.slug))
          .sort((a, b) => a.number - b.number)
          .map((lab) => ({
            slug: lab.slug,
            title: lab.title,
            stages: lab.stages.map((stage) => ({
              key: stage.key,
              value: stageValue(lab, stage),
              solves: stageSolves(lab, stage),
            })),
          }))
      : [],
  }
}

/** Like the backend: a scheduled start that is due starts the session when it is next read. */
function applyScheduledStart() {
  const { state: current, startsAt, startDurationMinutes } = state.event
  if (current !== 'PENDING' || !startsAt || Date.now() < startsAt) return
  state.event = {
    state: 'RUNNING',
    endsAt: startsAt + (startDurationMinutes ?? 0) * 60_000,
    pausedRemaining: 0,
    totalMs: (startDurationMinutes ?? 0) * 60_000,
    noLimit: startDurationMinutes == null,
  }
  save()
}

function eventObject() {
  applyScheduledStart()
  applyFreeze()
  const toFreeze = msToFreeze()
  const remaining = remainingEventSeconds()
  const startsAt = state.event.state === 'PENDING' ? (state.event.startsAt ?? null) : null
  return {
    state: state.event.state,
    endsAt:
      state.event.state === 'RUNNING' && !state.event.noLimit
        ? new Date(state.event.endsAt).toISOString()
        : null,
    remainingSeconds: state.event.state === 'PENDING' ? null : remaining,
    startsAt: startsAt ? new Date(startsAt).toISOString() : null,
    startsInSeconds: startsAt ? Math.max(0, Math.ceil((startsAt - Date.now()) / 1000)) : null,
    frozen: state.event.state === 'ENDED' || !!state.event.frozenAt,
    freezesInSeconds: toFreeze !== null && toFreeze > 0 ? Math.ceil(toFreeze / 1000) : null,
    registeredTeams: registeredTeams(),
  }
}

// ---------- instances ----------

function instanceObject(slug: string) {
  const inst = state.instances[slug]
  if (!inst || inst.expiresAt <= Date.now()) {
    if (inst) {
      delete state.instances[slug]
      save()
    }
    return { state: 'STOPPED', url: null, port: null, expiresAt: null, remainingSeconds: null }
  }
  const starting = Date.now() - inst.startedAt < STARTUP_MS
  return {
    state: starting ? 'STARTING' : 'RUNNING',
    url: starting ? null : `http://127.0.0.1:${inst.port}`,
    port: inst.port,
    expiresAt: new Date(inst.expiresAt).toISOString(),
    remainingSeconds: Math.max(0, Math.round((inst.expiresAt - Date.now()) / 1000)),
  }
}

function freePort(): number {
  const used = new Set(Object.values(state.instances).map((i) => i.port))
  for (;;) {
    const port = 20000 + Math.floor(Math.random() * 200)
    if (!used.has(port)) return port
  }
}

// ---------- labs ----------

function rotate<T>(items: T[], by: number): T[] {
  const n = items.length
  return items.map((_, i) => items[(i + by) % n]!)
}

function buildLab(lab: MockLab) {
  const teamId = state.team?.id ?? 0
  let tasksDone = 0
  let tasksTotal = 0
  let tasksClosed = 0
  const stages = lab.stages.map((stage) => {
    const captured = !!state.done[flagId(lab, stage)]
    const hintTaken = !!state.hints[flagId(lab, stage)]
    const tasks: unknown[] = []
    stage.questions.forEach((q, i) => {
      const id = questionId(lab, stage, i)
      tasks.push(
        textTask(
          id,
          'QUESTION',
          q.prompt,
          q.formatHint,
          shownPoints(lab, id, 10),
          q.hint ?? '',
          q.answers[0] ? maskAnswer(q.answers[0]) : null,
        ),
      )
    })
    tasks.push(
      textTask(
        flagId(lab, stage),
        'FLAG',
        'Submit the flag from your instance.',
        'FLAG{…} or just the part inside the braces',
        shownPoints(lab, flagId(lab, stage), stageValue(lab, stage)),
        stage.hint,
        `FLAG{${'*'.repeat(32)}}`,
      ),
    )
    stage.fixes.forEach((fix, i) => {
      const id = fixId(lab, stage, i)
      const choice = state.fixChoice[id]
      const answered = choice !== undefined
      const options = fix.options.map((o, j) => ({
        id: optionId(id, j),
        diff: o.diff,
        why: answered ? o.why : null,
        correct: answered ? o.correct : null,
        chosen: choice === optionId(id, j),
      }))
      tasks.push({
        id,
        kind: 'FIX',
        prompt: fix.prompt,
        formatHint: null,
        points: shownPoints(lab, id, fixPoints(lab)),
        done: !!state.done[id],
        locked: !captured,
        options: captured ? rotate(options, (teamId + i) % 4) : null,
        canAttempt: !answered,
        cooldownSeconds: 0,
        attemptsLeft: null,
        myAnswer: null,
        explanation: answered ? fix.explanation : null,
        answerMask: null,
        hasHint: false,
        hintTaken: false,
        hint: null,
        hintCost: 10,
      })
    })
    for (const task of tasks as { done: boolean; canAttempt: boolean; locked: boolean }[]) {
      tasksTotal++
      if (task.done) tasksDone++
      // Out of attempts (a question after three wrong answers, a fix answered wrongly).
      else if (!task.canAttempt && !task.locked) tasksClosed++
    }
    return {
      key: stage.key,
      title: stage.title,
      value: stageValue(lab, stage),
      solves: stageSolves(lab, stage),
      solvers: stageSolvers(lab, stage),
      flagCaptured: captured,
      hintTaken,
      hint: hintTaken ? stage.hint : null,
      hintCost: 10,
      tasks,
    }
  })
  return {
    slug: lab.slug,
    number: lab.number,
    title: lab.title,
    category: lab.category,
    tag: lab.tag,
    difficulty: lab.difficulty,
    format: lab.format,
    enabled: isLabEnabled(lab.slug),
    lifetimeMinutes: lab.lifetimeMinutes,
    description: lab.description,
    sourceFiles: lab.sourceFiles,
    canOpenSolution:
      !!state.team &&
      !!state.solutionsOnDemand &&
      state.event.state === 'RUNNING' &&
      !isSolutionVisible(lab.slug),
    solutionOpened: isSolutionOpened(lab.slug),
    solution: isSolutionVisible(lab.slug) ? lab.solution : null,
    takeaway: isSolutionVisible(lab.slug)
      ? '- Never trust what the browser sends.\n- Check it again on the server.'
      : null,
    solutionAnswers: isSolutionVisible(lab.slug)
      ? lab.stages.flatMap((stage) =>
          stage.questions.map((q) => ({
            stageTitle: stage.title,
            prompt: q.prompt,
            answer: q.answers[0] ?? '',
          })),
        )
      : null,
    solutionFixes: isSolutionVisible(lab.slug)
      ? lab.stages.flatMap((stage) =>
          stage.fixes.map((fix) => {
            const correct = fix.options.find((o) => o.correct)
            return {
              stageTitle: stage.title,
              prompt: fix.prompt,
              diff: correct?.diff ?? '',
              why: correct?.why ?? '',
              explanation: fix.explanation,
            }
          }),
        )
      : null,
    teamPoints: labPoints(lab),
    totalPoints: stageTotal(lab) * lab.stages.length,
    // The teams that solved the whole lab: its last stage's solvers.
    solvers: lab.stages.length ? stageSolvers(lab, lab.stages[lab.stages.length - 1]!) : [],
    tasksDone,
    tasksTotal,
    tasksClosed,
    stages,
    instance: instanceObject(lab.slug),
    commits: lab.commits ?? [],
    advisories: lab.advisories ?? [],
  }
}

const MAX_QUESTION_TRIES = 3
const maskAnswer = (text: string) => text.replace(/[\p{L}\p{N}]/gu, '*')

function textTask(
  id: string,
  kind: string,
  prompt: string,
  formatHint: string,
  points: number,
  hint = '',
  answerMask: string | null = null,
) {
  const hintTaken = !!state.hints[id]
  const attemptsLeft =
    kind === 'QUESTION' ? Math.max(0, MAX_QUESTION_TRIES - (state.questionTries?.[id] ?? 0)) : null
  const cooldown = Math.max(0, Math.ceil(((state.cooldownUntil[id] ?? 0) - Date.now()) / 1000))
  return {
    id,
    kind,
    prompt,
    formatHint,
    points,
    done: !!state.done[id],
    locked: false,
    options: null,
    canAttempt: !state.done[id] && attemptsLeft !== 0,
    cooldownSeconds: cooldown,
    attemptsLeft,
    myAnswer: state.done[id] ? (state.given?.[id] ?? null) : null,
    explanation: null,
    answerMask,
    hasHint: !!hint,
    hintTaken,
    hint: hintTaken && hint ? hint : null,
    hintCost: kind === 'QUESTION' ? 5 : 10,
  }
}

function findTask(taskId: string) {
  for (const lab of MOCK_LABS) {
    for (const stage of lab.stages) {
      const qi = stage.questions.findIndex((_, i) => questionId(lab, stage, i) === taskId)
      if (qi >= 0) return { lab, stage, kind: 'QUESTION' as const, index: qi }
      if (flagId(lab, stage) === taskId) return { lab, stage, kind: 'FLAG' as const, index: 0 }
      const fi = stage.fixes.findIndex((_, i) => fixId(lab, stage, i) === taskId)
      if (fi >= 0) return { lab, stage, kind: 'FIX' as const, index: fi }
    }
  }
  return null
}

function normalise(answer: string): string {
  return answer
    .trim()
    .replace(/\s+/g, ' ')
    .replace(/^["'`]+|["'`]+$/g, '')
    .replace(/\.$/, '')
    .replace(/\(\)$/, '')
    .toLowerCase()
}

// ---------- operations ----------

const fail = (error: string, message: string, extra: Record<string, unknown> = {}) => ({
  ok: false,
  error,
  message,
  ...extra,
})

function guard(): ReturnType<typeof fail> | null {
  if (!state.team) return fail('no_team', 'Join a team first.')
  if (state.event.state !== 'RUNNING')
    return fail('event_not_running', 'The session is not running.')
  return null
}

function visibleLabs() {
  if (state.event.state === 'PENDING' && !state.isStaff) return []
  // Like the backend: easiest first, then by number.
  const rank = (difficulty: string) => {
    const index = ['easy', 'medium', 'hard', 'insane'].indexOf(difficulty)
    return index === -1 ? 4 : index
  }
  return MOCK_LABS.filter((l) => state.isStaff || isLabEnabled(l.slug))
    .slice()
    .sort((a, b) => rank(a.difficulty) - rank(b.difficulty) || a.number - b.number)
    .map(buildLab)
}

function labBySlug(slug: unknown) {
  const lab = MOCK_LABS.find((l) => l.slug === slug)
  if (!lab || (state.event.state === 'PENDING' && !state.isStaff)) return null
  if (!state.isStaff && !isLabEnabled(lab.slug)) return null
  return buildLab(lab)
}

function submitAnswer(taskId: string, answer: string) {
  const blocked = guard()
  if (blocked) return blocked
  const found = findTask(taskId)
  if (!found || found.kind === 'FIX') return fail('unknown_task', 'Unknown task.')
  if (state.done[taskId]) return fail('already_done', 'Already answered.')
  if (found.kind === 'QUESTION' && (state.questionTries?.[taskId] ?? 0) >= MAX_QUESTION_TRIES)
    return fail('no_attempts_left', 'No attempts left for this question.', {
      lab: buildLab(found.lab),
    })
  const now = Date.now()
  const until = state.cooldownUntil[taskId] ?? 0
  if (until > now) {
    return fail('rate_limited', 'Too many wrong answers. Wait for the cooldown to end.', {
      cooldownSeconds: Math.ceil((until - now) / 1000),
      lab: buildLab(found.lab),
    })
  }
  let correct: boolean
  if (found.kind === 'FLAG') {
    const expected = normalise(mockFlag(found.lab.slug, found.stage.key))
    const given = normalise(answer)
    const inner = expected.slice(5, -1)
    correct = given === expected || given === inner
  } else {
    const q = found.stage.questions[found.index]!
    const accepted = [...q.answers.map(normalise), ...(state.acceptedAnswers[taskId] ?? [])]
    correct = accepted.includes(normalise(answer))
  }
  if (correct) {
    state.done[taskId] = true
    ;(state.given ??= {})[taskId] = answer.trim()
    if (found.kind === 'FLAG') state.flagAt[taskId] = Date.now()
    save()
    const lab = buildLab(found.lab)
    const points = found.kind === 'FLAG' ? stageValue(found.lab, found.stage) : 10
    return {
      ok: true,
      error: null,
      message: null,
      correct: true,
      pointsAwarded: isSolutionOpened(found.lab.slug) ? 0 : points,
      cooldownSeconds: 0,
      lab,
    }
  }
  if (found.kind === 'QUESTION') {
    const tries = (state.questionTries ??= {})
    tries[taskId] = (tries[taskId] ?? 0) + 1
    const typed = answer.trim().slice(0, 200)
    const counts = (state.wrongAnswers[taskId] ??= {})
    counts[typed] = (counts[typed] ?? 0) + 1
    const mine = (state.viewerWrong[taskId] ??= [])
    if (!mine.includes(normalise(answer))) mine.push(normalise(answer))
  }
  const recent = (state.wrong[taskId] ?? []).filter((t) => now - t < RATE_WINDOW_MS)
  recent.push(now)
  state.wrong[taskId] = recent
  let cooldownSeconds = 0
  if (recent.length >= RATE_MAX_WRONG) {
    state.cooldownUntil[taskId] = now + RATE_COOLDOWN_MS
    state.wrong[taskId] = []
    cooldownSeconds = RATE_COOLDOWN_MS / 1000
  }
  save()
  return {
    ok: true,
    error: null,
    message: cooldownSeconds
      ? 'Not correct. Too many attempts: wait 30 seconds before the next one.'
      : 'Not correct.',
    correct: false,
    pointsAwarded: 0,
    cooldownSeconds,
    lab: buildLab(found.lab),
  }
}

function submitFix(taskId: string, chosenId: string) {
  const blocked = guard()
  if (blocked) return blocked
  const found = findTask(taskId)
  if (!found || found.kind !== 'FIX') return fail('unknown_task', 'Unknown task.')
  if (!state.done[flagId(found.lab, found.stage)]) return fail('locked', 'Capture the flag first.')
  if (state.fixChoice[taskId] !== undefined)
    return fail('no_attempts_left', 'You already answered this fix question.')
  const fix = found.stage.fixes[found.index]!
  const index = fix.options.findIndex((_, i) => optionId(taskId, i) === chosenId)
  if (index < 0) return fail('unknown_task', 'Unknown option.')
  state.fixChoice[taskId] = chosenId
  const correct = fix.options[index]!.correct
  if (correct) state.done[taskId] = true
  save()
  return {
    ok: true,
    error: null,
    message: null,
    correct,
    pointsAwarded: correct && !isSolutionOpened(found.lab.slug) ? fixPoints(found.lab) : 0,
    cooldownSeconds: 0,
    lab: buildLab(found.lab),
  }
}

function takeTaskHint(taskId: string) {
  const blocked = guard()
  if (blocked) return blocked
  for (const lab of MOCK_LABS) {
    for (const stage of lab.stages) {
      const index = stage.questions.findIndex((_, i) => questionId(lab, stage, i) === taskId)
      const hint =
        taskId === flagId(lab, stage)
          ? stage.hint
          : index >= 0
            ? stage.questions[index]!.hint
            : null
      if (hint === null) continue
      if (!hint) return fail('no_hint', 'This task has no hint.')
      state.hints[taskId] = true
      save()
      return { ok: true, error: null, message: null, hint }
    }
  }
  return fail('unknown_task', 'This task does not exist.')
}

/** Like the backend: test instances of a facilitator without a team have this owner id. */
const FACILITATOR_ID = 999_999
const FACILITATOR_MAX_INSTANCES = 3

function instanceAction(action: string, labSlug: string) {
  const testing = state.isStaff && !state.team
  const blocked = testing ? null : guard()
  if (blocked) return blocked
  const lab = MOCK_LABS.find((l) => l.slug === labSlug)
  if (!lab || (!testing && !isLabEnabled(lab.slug)))
    return fail('lab_disabled', 'This lab is not open.')
  const now = Date.now()
  const current = instanceObject(labSlug)
  const lifetime = lab.lifetimeMinutes * 60_000
  switch (action) {
    case 'startInstance': {
      if (current.state === 'STOPPED') {
        const running = Object.keys(state.instances).filter(
          (slug) => instanceObject(slug).state !== 'STOPPED',
        )
        const limit = testing ? FACILITATOR_MAX_INSTANCES : (state.maxInstances ?? 1)
        if (running.length >= limit) {
          // Like the backend: the running labs, most recently started first.
          const started = (slug: string) =>
            Math.max(state.instances[slug]!.startedAt, state.instances[slug]!.restartedAt)
          return fail(
            'instance_limit',
            `${testing ? 'You already run' : 'Your team already runs'} ${limit} instance(s). Stop one first.`,
            {
              running: running
                .sort((a, b) => started(b) - started(a))
                .map((slug) => ({
                  labSlug: slug,
                  labTitle: MOCK_LABS.find((l) => l.slug === slug)?.title ?? slug,
                })),
            },
          )
        }
        state.instances[labSlug] = {
          port: freePort(),
          startedAt: now,
          expiresAt: now + lifetime,
          restartedAt: 0,
        }
      }
      break
    }
    case 'extendInstance': {
      const inst = state.instances[labSlug]
      if (!inst || current.state === 'STOPPED')
        return fail('not_running', 'No instance is running.')
      inst.expiresAt += EXTEND_MS
      break
    }
    case 'restartInstance': {
      const inst = state.instances[labSlug]
      if (!inst || current.state === 'STOPPED')
        return fail('not_running', 'No instance is running.')
      if (now - inst.restartedAt < RESTART_COOLDOWN_MS) {
        return fail('cooldown', 'Wait a few seconds before restarting again.', {
          instance: current,
        })
      }
      state.instances[labSlug] = {
        port: freePort(),
        startedAt: now,
        expiresAt: now + lifetime,
        restartedAt: now,
      }
      break
    }
    case 'stopInstance':
      delete state.instances[labSlug]
      break
  }
  save()
  return { ok: true, error: null, message: null, instance: instanceObject(labSlug) }
}

function createTeam(name: string) {
  const clean = name.trim()
  if (!clean) return fail('bad_name', 'Enter a team name.')
  if (clean.length > 40) return fail('bad_name', 'Use at most 40 characters.')
  if (otherTeams().some((t) => t.name.toLowerCase() === clean.toLowerCase())) {
    return fail('name_taken', 'That team name is taken.')
  }
  const code = Array.from(
    { length: 6 },
    () => 'ABCDEFGHJKMNPQRSTUVWXYZ23456789'[Math.floor(Math.random() * 31)],
  ).join('')
  state.team = { id: 7, name: clean, joinCode: code }
  state.teamCreatedAt = Date.now()
  save()
  return { ok: true, error: null, message: null, team: teamObject() }
}

function joinTeam(code: string) {
  if (code.trim().toUpperCase() === 'DEMO42') {
    state.team = { id: 3, name: 'Patch Tuesday (demo)', joinCode: 'DEMO42' }
    save()
    return { ok: true, error: null, message: null, team: teamObject() }
  }
  return fail('bad_code', 'No team has this join code.')
}

// ---------- facilitator ----------

/** A response with GraphQL errors next to the data, like the backend's `not_staff`. */
class WithErrors {
  constructor(
    readonly data: unknown,
    readonly errors: { message: string }[],
  ) {}
}

function staffGuard(): ReturnType<typeof fail> | null {
  return state.isStaff ? null : fail('not_staff', 'Sign in as a facilitator first.')
}

const ok = () => ({ ok: true, error: null, message: null })

function teamName(id: number): string {
  if (state.team?.id === id) return state.team.name
  return OTHER_TEAMS.find((t) => t.id === id)?.name ?? `Team ${id}`
}

function control(limit: number) {
  const now = Date.now()
  state.otherInstances = state.otherInstances.filter(
    (i) => i.expiresAt > now && !state.deletedTeams.includes(i.teamId),
  )
  const own = state.team
  const owner = own ?? { id: FACILITATOR_ID, name: 'Facilitator test' }
  const ownInstances = Object.keys(state.instances)
    .map((slug) => ({ slug, obj: instanceObject(slug) }))
    .filter(({ obj }) => obj.state !== 'STOPPED')
    .map(({ slug, obj }) => ({
      labSlug: slug,
      teamId: owner.id,
      teamName: owner.name,
      port: obj.port!,
      remainingSeconds: obj.remainingSeconds!,
    }))
  const rows = liveRows()
  const wrong = Object.entries(state.wrongAnswers)
    .flatMap(([taskId, answers]) => {
      const found = findTask(taskId)
      if (!found || found.kind !== 'QUESTION') return []
      const prompt = found.stage.questions[found.index]!.prompt
      return Object.entries(answers).map(([answer, count]) => ({
        taskId,
        labSlug: found.lab.slug,
        prompt,
        answer,
        count,
      }))
    })
    .sort((a, b) => b.count - a.count || a.labSlug.localeCompare(b.labSlug))
    .slice(0, limit)
  return {
    event: eventObject(),
    defaultLifetimeMinutes: state.defaultLifetimeMinutes,
    solutionsOnDemand: !!state.solutionsOnDemand,
    maxInstances: state.maxInstances ?? 1,
    freezePercent: freezePercent(),
    labs: [...MOCK_LABS]
      .sort((a, b) => a.number - b.number)
      .map((lab) => ({
        slug: lab.slug,
        number: lab.number,
        title: lab.title,
        format: lab.format,
        enabled: isLabEnabled(lab.slug),
        solutionRevealed: isSolutionRevealed(lab.slug),
      })),
    teams: [
      ...otherTeams().map((t) => ({
        id: t.id,
        name: t.name,
        joinCode: t.joinCode,
        createdAt: new Date(state.seededAt - t.createdMinutesAgo * 60_000).toISOString(),
      })),
      ...(own
        ? [
            {
              id: own.id,
              name: own.name,
              joinCode: own.joinCode,
              createdAt: new Date(state.teamCreatedAt).toISOString(),
            },
          ]
        : []),
    ]
      .map((t) => {
        const row = rows.find((r) => r.teamId === t.id)
        return { ...t, score: row?.score ?? 0, flags: row?.flags ?? 0 }
      })
      .sort((a, b) => a.createdAt.localeCompare(b.createdAt)),
    instances: [
      ...ownInstances,
      ...state.otherInstances.map((i) => ({
        labSlug: i.labSlug,
        teamId: i.teamId,
        teamName: teamName(i.teamId),
        port: i.port,
        remainingSeconds: Math.round((i.expiresAt - now) / 1000),
      })),
    ].sort((a, b) => a.remainingSeconds - b.remainingSeconds),
    wrongAnswers: wrong,
    foreignFlags: state.foreignFlags
      .filter((f) => !state.deletedTeams.includes(f.by))
      .sort((a, b) => b.createdAt - a.createdAt)
      .slice(0, limit)
      .map((f) => ({
        labSlug: f.labSlug,
        stageKey: f.stageKey,
        submittedByTeamId: f.by,
        submittedByTeamName: teamName(f.by),
        ownerTeamId: f.owner,
        ownerTeamName: teamName(f.owner),
        createdAt: new Date(f.createdAt).toISOString(),
      })),
  }
}

function wipeResults() {
  state.done = {}
  state.hints = {}
  state.solutionOpened = {}
  state.fixChoice = {}
  state.wrong = {}
  state.questionTries = {}
  state.given = {}
  state.cooldownUntil = {}
  state.flagAt = {}
  state.wrongAnswers = {}
  state.viewerWrong = {}
  state.foreignFlags = []
  state.wiped = true
}

function eventAction(action: string, durationMinutes: unknown, startAt?: unknown) {
  const blocked = staffGuard()
  if (blocked) return blocked
  const current = state.event.state
  const badState = (verb: string) =>
    fail('invalid_state', `Cannot ${verb}: the session is ${current.toLowerCase()}.`, {
      event: eventObject(),
    })
  switch (action) {
    case 'START': {
      // Like the backend: the duration is checked first, and a session starts only from
      // PENDING (an ended session must be reset first).
      const minutes = Number(durationMinutes ?? 0)
      if (durationMinutes != null && (!Number.isInteger(minutes) || minutes < 1))
        return fail('invalid_duration', 'Duration must be at least 1 minute.')
      if (current !== 'PENDING') return badState('start')
      state.event = {
        state: 'RUNNING',
        endsAt: Date.now() + minutes * 60_000,
        pausedRemaining: 0,
        totalMs: minutes * 60_000,
        noLimit: durationMinutes == null,
      }
      break
    }
    case 'SCHEDULE': {
      const at = typeof startAt === 'string' ? Date.parse(startAt) : NaN
      const minutes = Number(durationMinutes ?? 0)
      if (Number.isNaN(at)) return fail('invalid_start', 'Choose the date and time of the start.')
      if (at <= Date.now()) return fail('invalid_start', 'The start must be in the future.')
      if (durationMinutes != null && (!Number.isInteger(minutes) || minutes < 1))
        return fail('invalid_duration', 'Duration must be at least 1 minute.')
      if (current !== 'PENDING') return badState('schedule')
      state.event.startsAt = at
      state.event.startDurationMinutes = durationMinutes == null ? null : minutes
      break
    }
    case 'UNSCHEDULE':
      if (current !== 'PENDING' || !state.event.startsAt) return badState('unschedule')
      state.event.startsAt = null
      state.event.startDurationMinutes = null
      break
    case 'PAUSE':
      if (current !== 'RUNNING') return badState('pause')
      state.event.pausedRemaining = Math.max(0, state.event.endsAt - Date.now())
      state.event.state = 'PAUSED'
      break
    case 'EXTEND': {
      const minutes = Number(durationMinutes)
      if (!Number.isInteger(minutes) || minutes < 1)
        return fail('invalid_duration', 'Add at least 1 minute.')
      if (state.event.noLimit && (current === 'RUNNING' || current === 'PAUSED')) {
        // Like the backend: a session without a time limit gets one, counted from now.
        state.event.noLimit = false
        state.event.endsAt = Date.now() + minutes * 60_000
        state.event.pausedRemaining = minutes * 60_000
        state.event.totalMs = 0
      } else if (current === 'RUNNING') state.event.endsAt += minutes * 60_000
      else if (current === 'PAUSED') state.event.pausedRemaining += minutes * 60_000
      else if (current === 'ENDED')
        // Like the backend: an ended session is reopened for that long, from now.
        state.event = {
          ...state.event,
          state: 'RUNNING',
          endsAt: Date.now() + minutes * 60_000,
          totalMs: 0,
          noLimit: false,
        }
      else return badState('extend')
      state.event.totalMs = (state.event.totalMs ?? 0) + minutes * 60_000
      break
    }
    case 'NO_LIMIT':
      if ((current !== 'RUNNING' && current !== 'PAUSED') || state.event.noLimit)
        return badState('remove the time limit')
      state.event.noLimit = true
      state.event.totalMs = 0
      break
    case 'RESUME':
      if (current !== 'PAUSED') return badState('resume')
      state.event.endsAt = Date.now() + state.event.pausedRemaining
      state.event.state = 'RUNNING'
      break
    case 'END':
      if (current !== 'RUNNING' && current !== 'PAUSED') return badState('end')
      state.event.state = 'ENDED'
      break
    case 'RESET':
      wipeResults()
      state.event = { state: 'PENDING', endsAt: 0, pausedRemaining: 0 }
      break
    default:
      return fail('bad_request', 'Unknown action.')
  }
  save()
  return { ...ok(), event: eventObject() }
}

/** Like the backend: the team sees the solution and earns no more points on the lab. */
function openSolution(slug: string) {
  if (!state.team) return fail('no_team', 'Join a team first.')
  if (!knownLab(slug) || !isLabEnabled(slug)) return fail('unknown_lab', 'No such lab.')
  if (isSolutionVisible(slug)) return ok()
  if (state.event.state !== 'RUNNING')
    return fail('event_not_running', 'The session is not running.')
  if (!state.solutionsOnDemand)
    return fail('solutions_off', 'The facilitator has not allowed teams to open solutions.')
  state.solutionOpened = { ...state.solutionOpened, [slug]: Object.keys(state.done) }
  save()
  return ok()
}

function staffMutation(run: () => ReturnType<typeof fail> | null) {
  const blocked = staffGuard()
  if (blocked) return blocked
  const failed = run()
  if (failed) return failed
  save()
  return ok()
}

const knownLab = (slug: unknown) => MOCK_LABS.some((l) => l.slug === slug)

function deleteTeam(teamId: number) {
  if (state.team?.id === teamId) {
    state.team = null
    state.done = {}
    state.hints = {}
    state.solutionOpened = {}
    state.fixChoice = {}
    state.instances = {}
    state.flagAt = {}
    return null
  }
  if (!otherTeams().some((t) => t.id === teamId)) return fail('unknown_team', 'No such team.')
  state.deletedTeams.push(teamId)
  return null
}

function acceptAnswer(taskId: string, answer: string) {
  const found = findTask(taskId)
  if (!found || found.kind !== 'QUESTION') return fail('unknown_task', 'Unknown task.')
  const norm = normalise(answer)
  const accepted = (state.acceptedAnswers[taskId] ??= [])
  if (!accepted.includes(norm)) accepted.push(norm)
  // Regrade: drop the answer from the wrong list and credit the viewer if they gave it.
  const counts = state.wrongAnswers[taskId] ?? {}
  for (const key of Object.keys(counts)) if (normalise(key) === norm) delete counts[key]
  if (state.viewerWrong[taskId]?.includes(norm)) state.done[taskId] = true
  return null
}

function stopTeamInstance(labSlug: string, teamId: number) {
  if ((state.team?.id ?? FACILITATOR_ID) === teamId) delete state.instances[labSlug]
  state.otherInstances = state.otherInstances.filter(
    (i) => !(i.labSlug === labSlug && i.teamId === teamId),
  )
  return null
}

type Vars = Record<string, any>

const OPERATIONS: Record<string, (v: Vars) => unknown> = {
  Session: () => ({ event: eventObject(), viewer: { isStaff: state.isStaff, team: teamObject() } }),
  Viewer: () => ({ viewer: { isStaff: state.isStaff, team: teamObject() } }),
  Event: () => ({ event: eventObject() }),
  Labs: () => ({ labs: visibleLabs() }),
  Lab: (v) => ({ lab: labBySlug(v.slug) }),
  LabState: (v) => ({ lab: labBySlug(v.slug) }),
  LabMaterialIndex: () => ({ labs: visibleLabs() }),
  LabCommits: (v) => ({ lab: labBySlug(v.slug) }),
  LabAdvisories: (v) => ({ lab: labBySlug(v.slug) }),
  CreateTeam: (v) => ({ createTeam: createTeam(String(v.name ?? '')) }),
  JoinTeam: (v) => ({ joinTeam: joinTeam(String(v.code ?? '')) }),
  LeaveTeam: () => {
    state.team = null
    save()
    return { leaveTeam: { ok: true, error: null, message: null } }
  },
  SubmitAnswer: (v) => ({ submitAnswer: submitAnswer(String(v.taskId), String(v.answer ?? '')) }),
  SubmitFix: (v) => ({ submitFix: submitFix(String(v.taskId), String(v.optionId)) }),
  OpenSolution: (v) => ({ openSolution: openSolution(String(v.labSlug)) }),
  TakeTaskHint: (v) => ({ takeTaskHint: takeTaskHint(String(v.taskId)) }),
  StartInstance: (v) => ({ startInstance: instanceAction('startInstance', String(v.labSlug)) }),
  ExtendInstance: (v) => ({ extendInstance: instanceAction('extendInstance', String(v.labSlug)) }),
  RestartInstance: (v) => ({
    restartInstance: instanceAction('restartInstance', String(v.labSlug)),
  }),
  StopInstance: (v) => ({ stopInstance: instanceAction('stopInstance', String(v.labSlug)) }),
  Leaderboard: () => ({ leaderboard: leaderboard() }),
  Control: (v) =>
    state.isStaff
      ? { control: control(Number(v.limit ?? 50)) }
      : new WithErrors({ control: null }, [{ message: 'not_staff' }]),
  EventAction: (v) => ({
    eventAction: eventAction(String(v.action), v.durationMinutes, v.startAt),
  }),
  SetLabEnabled: (v) => ({
    setLabEnabled: staffMutation(() => {
      if (!knownLab(v.slug)) return fail('unknown_lab', 'Unknown lab.')
      state.labEnabled[v.slug] = !!v.enabled
      return null
    }),
  }),
  ApplyLabPreset: (v) => ({
    applyLabPreset: staffMutation(() => {
      const preset = String(v.preset)
      if (!['all', 'none'].includes(preset)) return fail('bad_request', 'Unknown preset.')
      for (const lab of MOCK_LABS) state.labEnabled[lab.slug] = preset === 'all'
      return null
    }),
  }),
  SetSolutionRevealed: (v) => ({
    setSolutionRevealed: staffMutation(() => {
      if (!knownLab(v.slug)) return fail('unknown_lab', 'Unknown lab.')
      state.solutionRevealed[v.slug] = !!v.revealed
      if (!v.revealed) state.solutionsRevealed = false
      return null
    }),
  }),
  SetSolutionsOnDemand: (v) => ({
    setSolutionsOnDemand: staffMutation(() => {
      state.solutionsOnDemand = !!v.enabled
      return null
    }),
  }),
  SetMaxInstances: (v) => ({
    setMaxInstances: staffMutation(() => {
      const count = Number(v.count)
      if (!Number.isInteger(count) || count < 1 || count > 10)
        return fail('invalid_limit', 'The limit must be 1 to 10 instances.')
      state.maxInstances = count
      return null
    }),
  }),
  SetLeaderboardFreeze: (v) => ({
    setLeaderboardFreeze: staffMutation(() => {
      const percent = v.percent == null ? null : Number(v.percent)
      if (percent !== null && (!Number.isInteger(percent) || percent < 1 || percent > 99))
        return fail('invalid_freeze', 'The freeze must be at 1 to 99% of the time.')
      state.freezePercent = percent
      return null
    }),
  }),
  SetDefaultLifetime: (v) => ({
    setDefaultLifetime: staffMutation(() => {
      const minutes = Number(v.minutes)
      if (!Number.isInteger(minutes) || minutes < 5 || minutes > 240)
        return fail('invalid_lifetime', 'The lifetime must be between 5 and 240 minutes.')
      state.defaultLifetimeMinutes = minutes
      return null
    }),
  }),
  DeleteTeam: (v) => ({ deleteTeam: staffMutation(() => deleteTeam(Number(v.teamId))) }),
  AcceptAnswer: (v) => ({
    acceptAnswer: staffMutation(() => acceptAnswer(String(v.taskId), String(v.answer ?? ''))),
  }),
  StopTeamInstance: (v) => ({
    stopTeamInstance: staffMutation(() => stopTeamInstance(String(v.labSlug), Number(v.teamId))),
  }),
}

// ---------- adapter ----------

function respond(config: InternalAxiosRequestConfig, status: number, data: unknown): AxiosResponse {
  return { data, status, statusText: String(status), headers: {}, config, request: {} }
}

const delay = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

export function createMockAdapter(options: { latency?: boolean } = {}): AxiosAdapter {
  const latency = options.latency ?? true
  return async (config) => {
    if (latency) await delay(120 + Math.random() * 180)
    const url = config.url ?? ''
    const method = (config.method ?? 'get').toLowerCase()

    if (method === 'get' && url.startsWith('/api/csrf/')) {
      return respond(config, 200, { csrfToken: CSRF_TOKEN })
    }
    if (method === 'post' && url.startsWith('/graphql')) {
      if (config.headers?.get?.('X-CSRFToken') !== CSRF_TOKEN) {
        const res = respond(config, 403, { detail: 'CSRF token missing' })
        throw Object.assign(new Error('Request failed with status code 403'), {
          isAxiosError: true,
          config,
          response: res,
        })
      }
      const body = typeof config.data === 'string' ? JSON.parse(config.data) : config.data
      const name = /^\s*(?:query|mutation)\s+(\w+)/.exec(body?.query ?? '')?.[1] ?? ''
      const op = OPERATIONS[name]
      if (!op)
        return respond(config, 200, {
          data: null,
          errors: [{ message: `Mock: unknown operation ${name}` }],
        })
      const result = op(body.variables ?? {})
      if (result instanceof WithErrors) {
        return respond(config, 200, { data: result.data, errors: result.errors })
      }
      return respond(config, 200, { data: result })
    }
    return respond(config, 404, { detail: 'Not found (mock)' })
  }
}

// ---------- demo controls ----------

const controls = {
  /** Switch the session state: PENDING, RUNNING, PAUSED or ENDED. */
  setEvent(next: EventState, minutes = 30) {
    if (next === 'RUNNING') {
      state.event.endsAt =
        state.event.state === 'PAUSED'
          ? Date.now() + state.event.pausedRemaining
          : Date.now() + minutes * 60_000
    }
    if (next === 'PAUSED')
      state.event.pausedRemaining = Math.max(0, state.event.endsAt - Date.now())
    state.event.state = next
    save()
  },
  setStaff(isStaff: boolean) {
    state.isStaff = isStaff
    save()
  },
  revealSolutions(revealed = true) {
    state.solutionsRevealed = revealed
    if (!revealed) state.solutionRevealed = {}
    save()
  },
  /** The flags the mock accepts, per lab and stage. */
  flags() {
    return Object.fromEntries(
      MOCK_LABS.flatMap((lab) =>
        lab.stages.map((s) => [`${lab.slug}/${s.key}`, mockFlag(lab.slug, s.key)]),
      ),
    )
  },
  reset() {
    state = freshState()
    save()
  },
  state: () => state,
}

if (typeof window !== 'undefined') {
  ;(window as any).__ctfMock = controls
}
