import { afterEach, describe, expect, it, vi } from 'vitest'
import AppBar from '~/components/layout/AppBar.vue'
import NavDrawer from '~/components/layout/NavDrawer.vue'
import LabTile from '~/components/labs/LabTile.vue'
import MetricCard from '~/components/labs/MetricCard.vue'
import DifficultyPill from '~/components/common/DifficultyPill.vue'
import SourceBrowser from '~/components/lab/SourceBrowser.vue'
import StageBlock from '~/components/lab/StageBlock.vue'
import HintButton from '~/components/lab/HintButton.vue'
import { setServices } from '~/services'
import type { Event, Team } from '~/graphql/types'
import { TOOLS } from '~/utils/toolbox/registry'
import { fakeServices, flush, makeStage, makeTask, mountWith } from './helpers'

const team: Team = { id: 7, name: 'Root Cause', joinCode: 'K7QX2M', score: 489, rank: 2 }
const event: Event = { state: 'RUNNING', remainingSeconds: 1500, frozen: false, registeredTeams: 6 }

afterEach(() => {
  setServices(null)
  document.body.innerHTML = ''
  vi.useRealTimers()
})

describe('AppBar', () => {
  it('shows the logo text, the session countdown, the team and its score', () => {
    const wrapper = mountWith(AppBar, {
      layout: true,
      props: { event, team, isStaff: false, showMenu: true },
    })
    expect(wrapper.text()).toContain('L&C CTF')
    expect(wrapper.get('[data-test="session-timer"]').text()).toContain('25:00 left')
    expect(wrapper.get('[data-test="team-name"]').text()).toBe('Root Cause')
    expect(wrapper.get('[data-test="team-score"]').text()).toContain('489 pts')
  })

  it('ticks the session countdown locally', async () => {
    vi.useFakeTimers()
    const wrapper = mountWith(AppBar, { layout: true, props: { event, team, isStaff: false } })
    await vi.advanceTimersByTimeAsync(3000)
    expect(wrapper.get('[data-test="session-timer"]').text()).toContain('24:57 left')
  })

  it('shows the pending state and the facilitator pill without a team', () => {
    const wrapper = mountWith(AppBar, {
      layout: true,
      props: {
        event: { ...event, state: 'PENDING', remainingSeconds: null },
        team: null,
        isStaff: true,
      },
    })
    expect(wrapper.get('[data-test="session-timer"]').text()).toContain('Waiting to start')
    expect(wrapper.find('[data-test="staff-pill"]').exists()).toBe(true)
  })

  it('says when the session has no time limit', async () => {
    const wrapper = mountWith(AppBar, {
      layout: true,
      props: { event: { ...event, remainingSeconds: null }, team, isStaff: false },
    })
    expect(wrapper.get('[data-test="session-timer"]').text()).toBe('No time limit')
    await wrapper.setProps({ event: { ...event, state: 'PAUSED', remainingSeconds: null } })
    expect(wrapper.get('[data-test="session-timer"]').text()).toBe('Session paused')
  })

  it('counts down to a scheduled start', async () => {
    vi.useFakeTimers()
    const wrapper = mountWith(AppBar, {
      layout: true,
      props: {
        event: { ...event, state: 'PENDING', remainingSeconds: null, startsInSeconds: 125 },
        team,
        isStaff: false,
      },
    })
    expect(wrapper.get('[data-test="session-timer"]').text()).toContain('Starts in 2:05')
    await vi.advanceTimersByTimeAsync(5000)
    expect(wrapper.get('[data-test="session-timer"]').text()).toContain('Starts in 2:00')
  })

  it('renders a hostile team name as text', () => {
    const wrapper = mountWith(AppBar, {
      layout: true,
      props: { event, team: { ...team, name: '<img src=x onerror=alert(1)>' }, isStaff: false },
    })
    expect(wrapper.find('img').exists()).toBe(false)
    expect(wrapper.get('[data-test="team-name"]').text()).toBe('<img src=x onerror=alert(1)>')
  })
})

describe('NavDrawer', () => {
  it('lists the team sections and marks the active item', () => {
    const wrapper = mountWith(NavDrawer, {
      layout: true,
      props: { isStaff: false, currentPath: '/labs/price-tag', team, modelValue: true },
    })
    expect(wrapper.text()).toContain('Challenge')
    expect(wrapper.find('[data-test="nav-control"]').exists()).toBe(false)
    const labs = wrapper.get('[data-test="nav-labs"]')
    expect(labs.classes()).toContain('nav-row--active')
    expect(labs.attributes('aria-current')).toBe('page')
    expect(wrapper.get('[data-test="nav-leaderboard"]').classes()).not.toContain('nav-row--active')
    expect(wrapper.get('[data-test="drawer-team"]').text()).toContain('K7QX2M')
  })

  it('shows the Toolbox as a dropdown with one link per tool', async () => {
    const wrapper = mountWith(NavDrawer, {
      layout: true,
      props: { isStaff: false, currentPath: '/', team, modelValue: true },
    })
    const toggle = wrapper.get('[data-test="nav-toolbox"]')
    expect(toggle.element.tagName).toBe('BUTTON')
    expect(toggle.attributes('aria-expanded')).toBe('false')
    await toggle.trigger('click')
    expect(toggle.attributes('aria-expanded')).toBe('true')
    expect(wrapper.get('[data-test="nav-tool-base64"]').attributes('href')).toBe('/toolbox/base64')
    expect(wrapper.findAll('.nav-row--child')).toHaveLength(TOOLS.length)
    expect(wrapper.get('[data-test="nav-tool-django-signer"]').text()).toContain('Django signer')
    expect(wrapper.get('[data-test="nav-tool-commit-viewer"]').attributes('href')).toBe(
      '/toolbox/commit-viewer',
    )
    expect(wrapper.get('[data-test="nav-tool-advisory-viewer"]').text()).toContain(
      'Advisory viewer',
    )
    expect(wrapper.find('[data-test="nav-control-session"]').exists()).toBe(false)
  })

  it('opens the Toolbox on a tool page with that tool marked', async () => {
    const wrapper = mountWith(NavDrawer, {
      layout: true,
      props: { isStaff: false, currentPath: '/toolbox/json', team, modelValue: true },
    })
    const toggle = wrapper.get('[data-test="nav-toolbox"]')
    expect(toggle.attributes('aria-expanded')).toBe('true')
    expect(toggle.classes()).not.toContain('nav-row--active')
    expect(wrapper.get('[data-test="nav-tool-json"]').classes()).toContain('nav-row--active')
    expect(wrapper.get('[data-test="nav-tool-json"]').attributes('aria-current')).toBe('page')
    expect(wrapper.get('[data-test="nav-tool-hash"]').classes()).not.toContain('nav-row--active')

    // Closed by hand on its own page: the group row carries the mark.
    await toggle.trigger('click')
    expect(toggle.attributes('aria-expanded')).toBe('false')
    expect(toggle.classes()).toContain('nav-row--active')
  })

  it('opens the Toolbox when the participant navigates to a tool, and leaves it as it is elsewhere', async () => {
    const wrapper = mountWith(NavDrawer, {
      layout: true,
      props: { isStaff: true, currentPath: '/', team, modelValue: true },
    })
    const toolbox = wrapper.get('[data-test="nav-toolbox"]')
    const control = wrapper.get('[data-test="nav-control"]')
    expect([toolbox.attributes('aria-expanded'), control.attributes('aria-expanded')]).toEqual([
      'false',
      'false',
    ])
    await wrapper.setProps({ currentPath: '/toolbox/hash' })
    expect(toolbox.attributes('aria-expanded')).toBe('true')
    expect(control.attributes('aria-expanded')).toBe('false')
    await wrapper.setProps({ currentPath: '/control/labs' })
    expect(control.attributes('aria-expanded')).toBe('true')
    expect(wrapper.get('[data-test="nav-control-labs"]').classes()).toContain('nav-row--active')
  })

  it('shows Control to staff as a dropdown with one link per section', async () => {
    const wrapper = mountWith(NavDrawer, {
      layout: true,
      props: { isStaff: true, currentPath: '/control/teams', team: null, modelValue: true },
    })
    const toggle = wrapper.get('[data-test="nav-control"]')
    expect(toggle.attributes('aria-expanded')).toBe('true')
    expect(
      ['session', 'labs', 'teams', 'instances', 'answers', 'flags'].map((key) =>
        wrapper.get(`[data-test="nav-control-${key}"]`).attributes('href'),
      ),
    ).toEqual([
      '/control/session',
      '/control/labs',
      '/control/teams',
      '/control/instances',
      '/control/answers',
      '/control/flags',
    ])
    expect(wrapper.get('[data-test="nav-control-teams"]').classes()).toContain('nav-row--active')
    expect(wrapper.get('[data-test="nav-control-labs"]').classes()).not.toContain('nav-row--active')
  })

  it('shows Control to staff, opened on its own pages', () => {
    const wrapper = mountWith(NavDrawer, {
      layout: true,
      props: { isStaff: true, currentPath: '/control', team: null, modelValue: true },
    })
    expect(wrapper.get('[data-test="nav-control"]').attributes('aria-expanded')).toBe('true')
    expect(wrapper.findAll('[data-test^="nav-control-"]')).toHaveLength(6)
    expect(wrapper.get('[data-test="nav-labs"]').classes()).not.toContain('nav-row--active')
  })
})

describe('MetricCard and DifficultyPill', () => {
  it('renders a metric', () => {
    const wrapper = mountWith(MetricCard, {
      props: { label: 'Score', value: 489, icon: 'mdi-star' },
    })
    expect(wrapper.get('[data-test="metric-value"]').text()).toBe('489')
  })

  it.each([
    ['easy', 'pill--sky', 'Easy'],
    ['medium', 'pill--amber', 'Medium'],
    ['hard', 'pill--orange', 'Hard'],
    ['insane', 'pill--red', 'Insane'],
  ])('uses the severity colour for %s', (difficulty, cls, label) => {
    const pill = mountWith(DifficultyPill, { props: { difficulty } })
    expect(pill.classes()).toContain(cls)
    expect(pill.text()).toBe(label)
  })
})

describe('LabTile', () => {
  const lab = {
    slug: 'price-tag',
    number: 1,
    title: 'Price tag',
    category: 'Design and error handling',
    tag: 'Trusting client input',
    difficulty: 'easy',
    format: 'GUIDED' as const,
    teamPoints: 0,
    totalPoints: 100,
    tasksClosed: 0,
    tasksDone: 2,
    tasksTotal: 5,
    stages: [makeStage({ value: 489, solves: 3, flagCaptured: false })],
  }

  it('shows format, difficulty, value, solves and progress', () => {
    const wrapper = mountWith(LabTile, { props: { lab } })
    expect(wrapper.get('[data-test="format-pill"]').text()).toContain('Guided')
    expect(wrapper.get('[data-test="difficulty-pill"]').classes()).toContain('pill--sky')
    expect(wrapper.get('[data-test="lab-value"]').text()).toMatch(/^0\s*of 100 pts$/)
    expect(wrapper.get('[data-test="lab-solves"]').text()).toBe('3 solves')
    expect(wrapper.get('[data-test="lab-progress"]').text()).toBe('2/5 tasks')
    expect(wrapper.find('[data-test="solved-badge"]').exists()).toBe(false)
    expect(wrapper.get('a').attributes('href')).toBe('/labs/price-tag')
  })

  it('shows Finished when nothing is left to do but a task was closed', () => {
    const captured = [makeStage({ flagCaptured: true })]
    const open = mountWith(LabTile, {
      props: { lab: { ...lab, tasksDone: 3, tasksClosed: 1, stages: captured } },
    })
    expect(open.find('[data-test="finished-badge"]').exists()).toBe(false)

    const done = mountWith(LabTile, {
      props: { lab: { ...lab, tasksDone: 3, tasksClosed: 2, stages: captured } },
    })
    expect(done.get('[data-test="finished-badge"]').text()).toContain('No tasks left')
    expect(done.find('[data-test="solved-badge"]').exists()).toBe(false)

    const perfect = mountWith(LabTile, {
      props: { lab: { ...lab, tasksDone: 5, tasksClosed: 0, stages: captured } },
    })
    expect(perfect.find('[data-test="finished-badge"]').exists()).toBe(false)
    expect(perfect.find('[data-test="solved-badge"]').exists()).toBe(true)
  })

  it('shows a green dot while the team has a live instance of the lab', () => {
    const stopped = mountWith(LabTile, {
      props: { lab: { ...lab, instance: { state: 'STOPPED' } } },
    })
    expect(stopped.find('[data-test="lab-live"]').exists()).toBe(false)
    expect(mountWith(LabTile, { props: { lab } }).find('[data-test="lab-live"]').exists()).toBe(
      false,
    )
    for (const state of ['RUNNING', 'STARTING'] as const) {
      const wrapper = mountWith(LabTile, { props: { lab: { ...lab, instance: { state } } } })
      expect(wrapper.get('[data-test="lab-live"]').attributes('title')).toContain('running')
    }
  })

  it('shows Solved only once every task is done, not when the flag is captured', () => {
    const captured = [makeStage({ flagCaptured: true })]
    const partial = mountWith(LabTile, {
      props: { lab: { ...lab, tasksDone: 4, stages: captured } },
    })
    expect(partial.find('[data-test="solved-badge"]').exists()).toBe(false)
    expect(partial.get('[data-test="lab-progress"]').text()).toBe('4/5 tasks')

    const done = mountWith(LabTile, { props: { lab: { ...lab, tasksDone: 5, stages: captured } } })
    expect(done.get('[data-test="solved-badge"]').classes()).toContain('pill--done')
  })

  it('shows a chained lab with the same card as any other lab', () => {
    const chain = {
      ...lab,
      format: 'CHAINED' as const,
      tasksDone: 1,
      tasksTotal: 4,
      stages: [
        makeStage({ key: 'a', title: 'Log in', flagCaptured: true, solves: 5 }),
        makeStage({ key: 'b', title: 'Admin', solves: 2 }),
      ],
    }
    const wrapper = mountWith(LabTile, { props: { lab: chain } })
    expect(wrapper.get('[data-test="format-pill"]').text()).toContain('Chained')
    expect(wrapper.find('[data-test="lab-stages"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="lab-flags"]').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('Log in')
    // Solves of the whole chain: the teams that reached its last stage.
    expect(wrapper.get('[data-test="lab-solves"]').text()).toBe('2 solves')
    expect(wrapper.get('[data-test="lab-progress"]').text()).toBe('1/4 tasks')
    expect(wrapper.find('[data-test="solved-badge"]').exists()).toBe(false)
  })

  it('counts a chained lab as solved once every flag is captured, fixes or not', () => {
    const chain = {
      ...lab,
      format: 'CHAINED' as const,
      tasksDone: 2,
      tasksTotal: 4,
      tasksClosed: 1,
      stages: [
        makeStage({ key: 'a', flagCaptured: true }),
        makeStage({ key: 'b', flagCaptured: true }),
      ],
    }
    const wrapper = mountWith(LabTile, { props: { lab: chain } })
    expect(wrapper.get('[data-test="solved-badge"]').classes()).toContain('pill--done')
  })
})

describe('SourceBrowser', () => {
  const files = [
    { path: 'shop/views.py', content: 'x = 1', language: 'python' },
    { path: 'shop/models.py', content: 'y = 2', language: 'python' },
    { path: 'shop/templates/shop/product.html', content: '<p></p>', language: 'markup' },
    { path: 'config/settings.py', content: 'z = 3', language: 'python' },
  ]

  it('shows the files as a folder tree and switches between them', async () => {
    const wrapper = mountWith(SourceBrowser, { props: { files } })
    expect(wrapper.findAll('[data-test="source-folder"]').map((f) => f.text())).toEqual([
      'shop',
      'templates',
      'shop',
      'config',
    ])
    expect(wrapper.findAll('[data-test="source-file"]').map((f) => f.text())).toEqual([
      'product.html',
      'views.py',
      'models.py',
      'settings.py',
    ])
    expect(wrapper.get('[data-test="source-code"]').attributes('data-file')).toBe('shop/views.py')
    const models = wrapper.findAll('[data-test="source-file"]')[2]!
    await models.trigger('click')
    expect(wrapper.get('[data-test="source-code"]').attributes('data-file')).toBe('shop/models.py')
    expect(models.attributes('aria-current')).toBe('true')
  })

  it('collapses and reopens a folder without losing the open file', async () => {
    const wrapper = mountWith(SourceBrowser, { props: { files } })
    const shop = wrapper.findAll('[data-test="source-folder"]')[0]!
    await shop.trigger('click')
    expect(shop.attributes('aria-expanded')).toBe('false')
    expect(wrapper.findAll('[data-test="source-file"]').map((f) => f.text())).toEqual([
      'settings.py',
    ])
    // The open file is still shown, and its closed folder is marked.
    expect(wrapper.get('[data-test="source-code"]').attributes('data-file')).toBe('shop/views.py')
    expect(shop.classes()).toContain('source-tree__row--holds')
    await shop.trigger('click')
    expect(wrapper.findAll('[data-test="source-file"]')).toHaveLength(4)
  })

  it('shows an empty state without files', () => {
    const wrapper = mountWith(SourceBrowser, { props: { files: [] } })
    expect(wrapper.find('[data-test="empty-state"]').exists()).toBe(true)
  })
})

describe('StageBlock and HintButton', () => {
  it('orders tasks: questions, flag, fix', () => {
    fakeServices({ labs: {} })
    const stage = makeStage({
      tasks: [
        makeTask({ id: 'fix', kind: 'FIX', locked: true }),
        makeTask({ id: 'flag', kind: 'FLAG' }),
        makeTask({ id: 'q1' }),
        makeTask({ id: 'q2' }),
      ],
    })
    const wrapper = mountWith(StageBlock, {
      props: { stage, format: 'GUIDED', index: 0 },
    })
    const kinds = wrapper
      .findAll('[data-test="answer-task"], [data-test="fix-task"]')
      .map((w) => w.attributes('data-kind') ?? 'FIX')
    expect(kinds).toEqual(['QUESTION', 'QUESTION', 'FLAG', 'FIX'])
    expect(wrapper.text()).toContain('Question 2')
  })

  it('opens the first task still to do, and only one task at a time', async () => {
    fakeServices({ labs: {} })
    const stage = makeStage({
      tasks: [
        makeTask({ id: 'q1', done: true, canAttempt: false }),
        makeTask({ id: 'q2' }),
        makeTask({ id: 'q3' }),
        makeTask({ id: 'flag', kind: 'FLAG', attemptsLeft: null }),
        makeTask({ id: 'fix', kind: 'FIX', locked: true, attemptsLeft: null }),
      ],
    })
    const wrapper = mountWith(StageBlock, { props: { stage, format: 'GUIDED', index: 0 } })
    const expanded = () =>
      wrapper.findAll('[data-test="task-toggle"]').map((b) => b.attributes('aria-expanded'))
    // q1 is done, so q2 is the one open on entering the lab.
    expect(expanded()).toEqual(['false', 'true', 'false', 'false', 'false'])

    // Opening another task closes the open one.
    await wrapper.findAll('[data-test="task-toggle"]')[3]!.trigger('click')
    expect(expanded()).toEqual(['false', 'false', 'false', 'true', 'false'])

    // Clicking the open task closes it: none open.
    await wrapper.findAll('[data-test="task-toggle"]')[3]!.trigger('click')
    expect(expanded()).toEqual(['false', 'false', 'false', 'false', 'false'])
  })

  it('moves on to the next task once the open one is done', async () => {
    vi.useFakeTimers()
    fakeServices({ labs: {} })
    const tasks = [makeTask({ id: 'q1' }), makeTask({ id: 'q2' })]
    const wrapper = mountWith(StageBlock, {
      props: { stage: makeStage({ tasks }), format: 'GUIDED', index: 0 },
    })
    const expanded = () =>
      wrapper.findAll('[data-test="task-toggle"]').map((b) => b.attributes('aria-expanded'))
    expect(expanded()).toEqual(['true', 'false'])
    await wrapper.setProps({
      stage: makeStage({ tasks: [makeTask({ id: 'q1', done: true }), makeTask({ id: 'q2' })] }),
    })
    expect(expanded()).toEqual(['true', 'false']) // the result stays visible for a moment
    await vi.advanceTimersByTimeAsync(1600)
    expect(expanded()).toEqual(['false', 'true'])
  })

  it('leaves a solved task open when the participant opens it to look at the answer', async () => {
    vi.useFakeTimers()
    fakeServices({ labs: {} })
    const stage = makeStage({
      tasks: [
        makeTask({ id: 'q1', done: true, canAttempt: false, myAnswer: 'price' }),
        makeTask({ id: 'q2' }),
      ],
    })
    const wrapper = mountWith(StageBlock, { props: { stage, format: 'GUIDED', index: 0 } })
    const expanded = () =>
      wrapper.findAll('[data-test="task-toggle"]').map((b) => b.attributes('aria-expanded'))
    expect(expanded()).toEqual(['false', 'true'])
    await wrapper.findAll('[data-test="task-toggle"]')[0]!.trigger('click')
    expect(expanded()).toEqual(['true', 'false'])
    await vi.advanceTimersByTimeAsync(5000)
    expect(expanded()).toEqual(['true', 'false'])
    // A data refresh that changes nothing does not move it either.
    await wrapper.setProps({ stage: makeStage({ tasks: stage.tasks.map((t) => ({ ...t })) }) })
    await vi.advanceTimersByTimeAsync(5000)
    expect(expanded()).toEqual(['true', 'false'])
  })

  it('skips a closed question when choosing the task to open', () => {
    fakeServices({ labs: {} })
    const stage = makeStage({
      tasks: [makeTask({ id: 'q1', attemptsLeft: 0, canAttempt: false }), makeTask({ id: 'q2' })],
    })
    const wrapper = mountWith(StageBlock, { props: { stage, format: 'GUIDED', index: 0 } })
    expect(
      wrapper.findAll('[data-test="task-toggle"]').map((b) => b.attributes('aria-expanded')),
    ).toEqual(['false', 'true'])
  })

  it('has no "Solved by" list of its own: the lab shows one for the whole lab', () => {
    fakeServices({ labs: {} })
    const wrapper = mountWith(StageBlock, {
      props: { stage: makeStage(), format: 'CHAINED', index: 0 },
    })
    expect(wrapper.find('[data-test="stage-solvers"]').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('Solved by')
  })

  it('asks for confirmation before taking a hint, then shows it', async () => {
    const takeHint = vi.fn().mockResolvedValue({ ok: true, hint: 'Look at the form.' })
    fakeServices({ labs: { takeHint } })
    const wrapper = mountWith(HintButton, {
      props: { task: makeTask({ id: 'q1', hasHint: true }) },
      attachTo: document.body,
    })
    expect(wrapper.get('[data-test="hint-button"]').text()).toContain('−10 pts')
    await wrapper.get('[data-test="hint-button"]').trigger('click')
    await flush()
    expect(document.body.querySelector('[data-test="confirm-dialog"]')?.textContent).toContain(
      '10 points',
    )
    expect(takeHint).not.toHaveBeenCalled()
    ;(document.body.querySelector('[data-test="confirm-ok"]') as HTMLElement).click()
    await flush()
    expect(takeHint).toHaveBeenCalledWith('q1')
    expect(wrapper.get('[data-test="hint-text"]').text()).toBe('Look at the form.')
    expect(wrapper.emitted('taken')).toHaveLength(1)
    wrapper.unmount()
  })

  it('shows a hint already taken', () => {
    fakeServices({ labs: {} })
    const wrapper = mountWith(HintButton, {
      props: { task: makeTask({ hasHint: true, hintTaken: true, hint: 'Old hint' }) },
    })
    expect(wrapper.find('[data-test="hint-button"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="hint-text"]').text()).toBe('Old hint')
  })

  it('shows nothing for a task without a hint', () => {
    fakeServices({ labs: {} })
    const wrapper = mountWith(HintButton, { props: { task: makeTask() } })
    expect(wrapper.find('[data-test="hint"]').exists()).toBe(false)
  })

  it('puts each hint inside its own question and none at the top of the stage', () => {
    fakeServices({ labs: {} })
    const stage = makeStage({
      tasks: [
        makeTask({ id: 'q1', hasHint: true }),
        makeTask({ id: 'q2' }),
        makeTask({ id: 'flag', kind: 'FLAG', hasHint: true }),
      ],
    })
    const wrapper = mountWith(StageBlock, { props: { stage, format: 'GUIDED', index: 0 } })
    const tasks = wrapper.findAll('[data-test="answer-task"]')
    expect(tasks.map((t) => t.find('[data-test="hint-button"]').exists())).toEqual([
      true,
      false,
      true,
    ])
    expect(wrapper.findAll('[data-test="hint-button"]')).toHaveLength(2)
  })
})
