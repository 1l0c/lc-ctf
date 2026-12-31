import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createApiClient } from '~/services/api'
import { createServices, type Services } from '~/services'

// The dev mock must support every operation the services use, with state changes.
describe('dev mock API', () => {
  let services: Services

  beforeEach(async () => {
    vi.resetModules()
    sessionStorage.clear()
    const { createMockAdapter } = await import('~/mock/adapter')
    services = createServices(createApiClient({ adapter: createMockAdapter({ latency: false }) }))
  })

  it('creates a team, answers a question and captures a flag', async () => {
    expect((await services.team.getViewer()).team).toBeNull()
    const created = await services.team.createTeam('Blue Team')
    expect(created.ok).toBe(true)
    expect(created.team?.joinCode).toMatch(/^[A-Z0-9]{6}$/)

    const labs = await services.labs.getLabs()
    expect(labs.length).toBeGreaterThan(5)
    const lab = (await services.labs.getLab('price-tag'))!
    const question = lab.stages[0]!.tasks.find((t) => t.kind === 'QUESTION')!
    const fix = lab.stages[0]!.tasks.find((t) => t.kind === 'FIX')!
    expect(fix.locked).toBe(true)
    expect(fix.options).toBeNull()

    const wrong = await services.labs.submitAnswer(question.id, 'amount')
    expect(wrong.correct).toBe(false)
    const right = await services.labs.submitAnswer(question.id, ' Price ')
    expect(right.correct).toBe(true)
    expect(right.lab!.stages![0]!.tasks.find((t) => t.id === question.id)!.done).toBe(true)

    const flag = lab.stages[0]!.tasks.find((t) => t.kind === 'FLAG')!
    const captured = await services.labs.submitAnswer(flag.id, 'FLAG{mock-price-tag-main}')
    expect(captured.correct).toBe(true)
    const unlocked = captured.lab!.stages![0]!.tasks.find((t) => t.kind === 'FIX')!
    expect(unlocked.locked).toBe(false)
    expect(unlocked.options).toHaveLength(4)
    expect(unlocked.options!.every((o) => o.correct === null && o.why === null)).toBe(true)

    const answered = await services.labs.submitFix(unlocked.id, unlocked.options![0]!.id)
    expect(answered.ok).toBe(true)
    const after = answered.lab!.stages![0]!.tasks.find((t) => t.kind === 'FIX')!
    expect(after.canAttempt).toBe(false)
    expect(after.explanation).toBeTruthy()
    expect(after.options!.every((o) => o.why)).toBe(true)
    const again = await services.labs.submitFix(unlocked.id, unlocked.options![1]!.id)
    expect(again.error).toBe('no_attempts_left')
  })

  it('starts, extends, restarts (with cooldown) and stops an instance', async () => {
    await services.team.createTeam('Blue Team')
    const started = await services.instances.start('price-tag')
    expect(started.ok).toBe(true)
    expect(started.instance?.state).toBe('STARTING')
    const extended = await services.instances.extend('price-tag')
    expect(extended.instance!.remainingSeconds!).toBeGreaterThan(15 * 60)
    expect((await services.instances.restart('price-tag')).ok).toBe(true)
    const tooSoon = await services.instances.restart('price-tag')
    expect(tooSoon.error).toBe('cooldown')
    expect(tooSoon.message).toBeTruthy()
    const stopped = await services.instances.stop('price-tag')
    expect(stopped.instance?.state).toBe('STOPPED')
  })

  it('serves sample commits and advisories, hidden with their lab', async () => {
    await services.team.createTeam('Blue Team')
    const index = await services.labs.getLabMaterialIndex()
    const helpdesk = index.find((l) => l.slug === 'helpdesk')!
    expect(helpdesk.commitCount).toBeGreaterThan(1)
    expect(helpdesk.advisoryCount).toBeGreaterThan(0)
    expect(index.find((l) => l.slug === 'remember-me')!.advisoryCount).toBe(1)
    expect(index.find((l) => l.slug === 'price-tag')!.commitCount).toBe(0)
    const commits = (await services.labs.getLabCommits('helpdesk'))!
    expect(commits[0]).toMatchObject({ hash: expect.stringMatching(/^[0-9a-f]{7,40}$/) })
    expect(commits.every((c) => c.diff && c.message && c.author && c.date)).toBe(true)
    const advisories = (await services.labs.getLabAdvisories('remember-me'))!
    expect(advisories[0]).toMatchObject({ severity: 'CRITICAL', fixed: '0.9.2' })
    expect(await services.labs.getLabCommits('nope')).toBeNull()

    ;(window as any).__ctfMock.setStaff(true)
    await services.control.setLabEnabled('helpdesk', false)
    ;(window as any).__ctfMock.setStaff(false)
    expect(await services.labs.getLabCommits('helpdesk')).toBeNull()
    const after = await services.labs.getLabMaterialIndex()
    expect(after.some((l) => l.slug === 'helpdesk')).toBe(false)
  })

  it('gives a facilitator without a team test instances before the session starts', async () => {
    ;(window as any).__ctfMock.setEvent('PENDING')
    ;(window as any).__ctfMock.setStaff(true)
    await services.control.setLabEnabled('price-tag', false)
    expect((await services.instances.start('price-tag')).ok).toBe(true)
    const mine = (await services.control.getControl())!.instances.find(
      (i) => i.teamName === 'Facilitator test',
    )!
    expect(mine.labSlug).toBe('price-tag')
    await services.control.stopTeamInstance('price-tag', mine.teamId)
    expect((await services.labs.getLab('price-tag'))!.instance.state).toBe('STOPPED')
    ;(window as any).__ctfMock.setStaff(false)
  })

  it('rejects mutations without a team', async () => {
    const res = await services.instances.start('price-tag')
    expect(res).toMatchObject({ ok: false, error: 'no_team' })
  })

  it('freezes the ranking but not the own score, and shows the final one at the end', async () => {
    await services.team.createTeam('Blue Team')
    ;(window as any).__ctfMock.setStaff(true)
    expect((await services.control.getControl())!.freezePercent).toBe(90)
    expect((await services.control.setLeaderboardFreeze(100)).error).toBe('invalid_freeze')
    expect((await services.control.setLeaderboardFreeze(40)).ok).toBe(true)
    const before = await services.leaderboard.getLeaderboard()
    expect(before.frozen).toBe(true)
    expect(before.frozenAt).toBeTruthy()

    const lab = (await services.labs.getLab('price-tag'))!
    const flag = lab.stages[0]!.tasks.find((t) => t.kind === 'FLAG')!
    await services.labs.submitAnswer(flag.id, 'FLAG{mock-price-tag-main}')
    expect((await services.leaderboard.getLeaderboard()).rows).toEqual(before.rows)
    const own = (await services.team.getViewer()).team!.score
    expect(own).toBeGreaterThan(before.rows.find((r) => r.isViewer)!.score)

    await services.control.eventAction('END')
    const final = await services.leaderboard.getLeaderboard()
    expect(final).toMatchObject({ frozen: true, frozenAt: null })
    expect(final.rows.find((r) => r.isViewer)!.score).toBe(own)
  })

  it('ranks the viewer on the leaderboard and lists lab values', async () => {
    await services.team.createTeam('Blue Team')
    let board = await services.leaderboard.getLeaderboard()
    expect(board.frozen).toBe(false)
    expect(board.rows.map((r) => r.rank)).toEqual(board.rows.map((_, i) => i + 1))
    const scores = board.rows.map((r) => r.score)
    expect([...scores].sort((a, b) => b - a)).toEqual(scores)
    expect(board.rows.filter((r) => r.isViewer)).toHaveLength(1)
    expect(board.labs.find((l) => l.slug === 'helpdesk')!.stages).toHaveLength(3)

    const lab = (await services.labs.getLab('price-tag'))!
    const flag = lab.stages[0]!.tasks.find((t) => t.kind === 'FLAG')!
    await services.labs.submitAnswer(flag.id, 'FLAG{mock-price-tag-main}')
    board = await services.leaderboard.getLeaderboard()
    const me = board.rows.find((r) => r.isViewer)!
    expect(me.flags).toBe(1)
    expect(me.lastFlagAt).toBeTruthy()
    expect((await services.team.getViewer()).team!.rank).toBe(me.rank)
  })

  it('refuses control to non-staff and every staff mutation', async () => {
    expect(await services.control.getControl()).toBeNull()
    expect(await services.control.eventAction('PAUSE')).toMatchObject({
      ok: false,
      error: 'not_staff',
    })
    expect(await services.control.deleteTeam(1)).toMatchObject({ ok: false, error: 'not_staff' })
  })

  it('runs the facilitator flows with state changes', async () => {
    ;(window as any).__ctfMock.setStaff(true)
    await services.team.createTeam('Blue Team')
    let control = (await services.control.getControl())!
    expect(control.labs.length).toBeGreaterThan(5)
    expect(control.teams.some((t) => t.name === 'Blue Team')).toBe(true)
    expect(control.instances.length).toBeGreaterThan(0)
    expect(control.wrongAnswers.length).toBeGreaterThan(0)
    expect(control.foreignFlags.length).toBeGreaterThan(0)

    // Session: pause, resume, end (frozen), reset (wiped).
    expect((await services.control.eventAction('PAUSE')).event?.state).toBe('PAUSED')
    expect((await services.control.eventAction('PAUSE')).error).toBe('invalid_state')
    expect((await services.control.eventAction('RESUME')).event?.state).toBe('RUNNING')
    const ended = await services.control.eventAction('END')
    expect(ended.event).toMatchObject({ state: 'ENDED', frozen: true })
    expect((await services.leaderboard.getLeaderboard()).frozen).toBe(true)
    expect((await services.control.eventAction('START', 0)).error).toBe('invalid_duration')
    expect((await services.control.eventAction('START', 45)).error).toBe('invalid_state')
    expect((await services.control.eventAction('RESET')).event?.state).toBe('PENDING')
    // A scheduled start counts down while pending, and can be cancelled.
    expect((await services.control.eventAction('SCHEDULE', 45)).error).toBe('invalid_start')
    const past = new Date(Date.now() - 60_000).toISOString()
    expect((await services.control.eventAction('SCHEDULE', 45, past)).error).toBe('invalid_start')
    const inFiveMinutes = new Date(Date.now() + 5 * 60_000).toISOString()
    const scheduled = await services.control.eventAction('SCHEDULE', 45, inFiveMinutes)
    expect(scheduled.event?.state).toBe('PENDING')
    expect(scheduled.event?.startsInSeconds).toBe(300)
    const cancelled = await services.control.eventAction('UNSCHEDULE')
    expect(cancelled.event?.startsInSeconds).toBeNull()
    expect((await services.control.eventAction('START', 45)).event?.remainingSeconds).toBe(2700)
    expect((await services.control.eventAction('NO_LIMIT')).event?.remainingSeconds).toBeNull()
    expect((await services.control.eventAction('NO_LIMIT')).error).toBe('invalid_state')
    expect((await services.control.eventAction('EXTEND', 45)).event?.remainingSeconds).toBe(2700)

    // Solutions on demand: off by default; opening one takes every point of the lab.
    expect((await services.labs.openSolution('notes')).error).toBe('solutions_off')
    expect((await services.control.setSolutionsOnDemand(true)).ok).toBe(true)
    expect((await services.control.getControl())!.solutionsOnDemand).toBe(true)
    expect((await services.labs.getLab('notes'))!.canOpenSolution).toBe(true)
    const notesBefore = (await services.labs.getLab('notes'))!
    expect((await services.labs.openSolution('notes')).ok).toBe(true)
    const openedLab = (await services.labs.getLab('notes'))!
    expect(openedLab.solution).toBeTruthy()
    expect(openedLab.solutionOpened).toBe(true)
    expect(openedLab.canOpenSolution).toBe(false)
    // It keeps what it had, and every unsolved task is worth 0.
    expect(openedLab.teamPoints).toBe(notesBefore.teamPoints)
    const openTasks = openedLab.stages.flatMap((s) => s.tasks).filter((task) => !task.done)
    expect(openTasks.length).toBeGreaterThan(0)
    expect(openTasks.every((task) => task.points === 0)).toBe(true)

    // Labs: presets, switches, solutions.
    await services.control.applyLabPreset('none')
    control = (await services.control.getControl())!
    expect(control.labs.every((l) => !l.enabled)).toBe(true)
    await services.control.applyLabPreset('all')
    await services.control.setLabEnabled('helpdesk', false)
    control = (await services.control.getControl())!
    expect(control.labs.find((l) => l.slug === 'helpdesk')!.enabled).toBe(false)
    expect(control.labs.find((l) => l.slug === 'price-tag')!.enabled).toBe(true)
    await services.control.setLabEnabled('price-tag', false)
    await services.control.setSolutionRevealed('notes', true)
    ;(window as any).__ctfMock.setStaff(false)
    const labs = await services.labs.getLabs()
    expect(labs.some((l) => l.slug === 'price-tag' || l.slug === 'helpdesk')).toBe(false)
    expect((await services.instances.start('price-tag')).error).toBe('lab_disabled')
    expect((await services.labs.getLab('notes'))!.solution).toBeTruthy()
    ;(window as any).__ctfMock.setStaff(true)

    // Lifetime, wrong answers (accept and regrade), instances, teams.
    expect((await services.control.setDefaultLifetime(25)).ok).toBe(true)
    expect((await services.control.setDefaultLifetime(1)).error).toBe('invalid_lifetime')
    const notes = (await services.labs.getLab('notes'))!
    const question = notes.stages[0]!.tasks.find((t) => t.kind === 'QUESTION')!
    expect((await services.labs.submitAnswer(question.id, 'show_note')).correct).toBe(false)
    control = (await services.control.getControl())!
    expect(control.defaultLifetimeMinutes).toBe(25)
    const wrong = control.wrongAnswers.find((w) => w.answer === 'show_note')!
    expect(wrong).toMatchObject({ taskId: question.id, labSlug: 'notes', count: 1 })
    expect((await services.control.acceptAnswer(wrong.taskId, wrong.answer)).ok).toBe(true)
    const regraded = (await services.labs.getLab('notes'))!
    expect(regraded.stages[0]!.tasks.find((t) => t.id === question.id)!.done).toBe(true)
    control = (await services.control.getControl())!
    expect(control.wrongAnswers.some((w) => w.answer === 'show_note')).toBe(false)

    const instance = control.instances[0]!
    await services.control.stopTeamInstance(instance.labSlug, instance.teamId)
    control = (await services.control.getControl())!
    expect(
      control.instances.some((i) => i.labSlug === instance.labSlug && i.teamId === instance.teamId),
    ).toBe(false)

    const hostile = control.teams.find((t) => t.name.startsWith('<img'))!
    expect((await services.control.deleteTeam(hostile.id)).ok).toBe(true)
    expect((await services.control.deleteTeam(hostile.id)).error).toBe('unknown_team')
    control = (await services.control.getControl())!
    expect(control.teams.some((t) => t.id === hostile.id)).toBe(false)
    expect(control.foreignFlags.some((f) => f.submittedByTeamId === hostile.id)).toBe(false)

    const reset = await services.control.eventAction('RESET')
    expect(reset.event?.state).toBe('PENDING')
    const board = await services.leaderboard.getLeaderboard()
    expect(board.rows.every((r) => r.score === 0 && r.flags === 0)).toBe(true)
    control = (await services.control.getControl())!
    expect(control.wrongAnswers).toEqual([])
    expect(control.foreignFlags).toEqual([])
  })
})
