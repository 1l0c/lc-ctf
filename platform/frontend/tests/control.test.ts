import { afterEach, describe, expect, it, vi } from 'vitest'
import { VSelect } from 'vuetify/components'
import DateTimeInput from '~/components/common/DateTimeInput.vue'
import ControlPanel from '~/components/control/ControlPanel.vue'
import { useSession } from '~/composables/useSession'
import { setServices } from '~/services'
import { ApiError } from '~/services/api'
import type { Control } from '~/graphql/types'
import { RouterLink } from 'vue-router'
import { fakeServices, flush, mountWith } from './helpers'

const HOSTILE = '<img src=x onerror=alert(1)>'

function makeControl(overrides: Partial<Control> = {}): Control {
  return {
    event: {
      state: 'RUNNING',
      remainingSeconds: 1500,
      endsAt: null,
      frozen: false,
      registeredTeams: 3,
    },
    defaultLifetimeMinutes: 15,
    maxInstances: 1,
    freezePercent: 90,
    solutionsOnDemand: false,
    labs: [
      {
        slug: 'price-tag',
        number: 1,
        title: 'Price tag',
        format: 'GUIDED',
        enabled: true,
        solutionRevealed: false,
      },
      {
        slug: 'helpdesk',
        number: 23,
        title: 'Helpdesk',
        format: 'CHAINED',
        enabled: false,
        solutionRevealed: false,
      },
    ],
    teams: [
      {
        id: 1,
        name: 'Null Pointers',
        joinCode: 'NP4X7Q',
        score: 1240,
        flags: 3,
        createdAt: '2026-11-12T09:00:00Z',
      },
      {
        id: 6,
        name: HOSTILE,
        joinCode: 'XS6S6S',
        score: 0,
        flags: 0,
        createdAt: '2026-11-12T09:05:00Z',
      },
    ],
    instances: [
      { labSlug: 'notes', teamId: 6, teamName: HOSTILE, port: 20023, remainingSeconds: 480 },
    ],
    wrongAnswers: [
      {
        taskId: 'price-tag:main:q0',
        labSlug: 'price-tag',
        prompt: 'Which form field does the server read the price from?',
        answer: '<script>alert(document.cookie)</script>',
        count: 4,
      },
    ],
    foreignFlags: [
      {
        labSlug: 'price-tag',
        stageKey: 'main',
        submittedByTeamId: 6,
        submittedByTeamName: HOSTILE,
        ownerTeamId: 1,
        ownerTeamName: 'Null Pointers',
        createdAt: '2026-11-12T09:20:00Z',
      },
    ],
    ...overrides,
  }
}

const OK = { ok: true, error: null, message: null }

function setup(control: Control | null = makeControl(), extra: Record<string, unknown> = {}) {
  const services = {
    getControl: vi.fn().mockResolvedValue(control),
    eventAction: vi.fn().mockResolvedValue({ ...OK, event: control?.event }),
    setLabEnabled: vi.fn().mockResolvedValue(OK),
    applyLabPreset: vi.fn().mockResolvedValue(OK),
    setSolutionRevealed: vi.fn().mockResolvedValue(OK),
    setSolutionsOnDemand: vi.fn().mockResolvedValue(OK),
    setDefaultLifetime: vi.fn().mockResolvedValue(OK),
    setMaxInstances: vi.fn().mockResolvedValue(OK),
    setLeaderboardFreeze: vi.fn().mockResolvedValue(OK),
    deleteTeam: vi.fn().mockResolvedValue(OK),
    acceptAnswer: vi.fn().mockResolvedValue(OK),
    stopTeamInstance: vi.fn().mockResolvedValue(OK),
    ...extra,
  }
  const getSession = vi.fn().mockResolvedValue({
    event: control?.event,
    viewer: { isStaff: true, team: null },
  })
  fakeServices({ control: services, event: { getSession } })
  return { services, getSession }
}

async function mountPanel() {
  const wrapper = mountWith(ControlPanel, {
    attachTo: document.body,
    global: { stubs: { NuxtLink: RouterLink } },
  })
  await flush()
  await flush()
  return wrapper
}

const dialog = () =>
  document.body.querySelector('[data-test="confirm-dialog"]') as HTMLElement | null
const click = async (selector: string) => {
  ;(document.body.querySelector(selector) as HTMLElement).click()
  await flush()
  await flush()
}

afterEach(() => {
  setServices(null)
  useSession().reset()
  document.body.innerHTML = ''
  vi.useRealTimers()
})

describe('Control page: access', () => {
  it('shows the facilitator sign-in state when control is null', async () => {
    setup(null)
    const wrapper = await mountPanel()
    expect(wrapper.get('[data-test="control-page"]').attributes('data-status')).toBe('notStaff')
    expect(wrapper.get('[data-test="staff-sign-in"]').text()).toContain('Sign in as facilitator')
    expect(wrapper.get('[data-test="staff-sign-in-link"]').attributes('href')).toBe(
      '/admin/login/?next=/control',
    )
    expect(wrapper.find('[data-test="session-card"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('shows the sign-in state when the API answers with a not_staff error', async () => {
    setup(null, { getControl: vi.fn().mockRejectedValue(new ApiError('not_staff', 'graphql')) })
    const wrapper = await mountPanel()
    expect(wrapper.find('[data-test="staff-sign-in"]').exists()).toBe(true)
    wrapper.unmount()
  })

  it('shows a retry state when the server cannot be reached', async () => {
    setup(null, { getControl: vi.fn().mockRejectedValue(new ApiError('down', 'network')) })
    const wrapper = await mountPanel()
    expect(wrapper.find('[data-test="control-error"]').exists()).toBe(true)
    wrapper.unmount()
  })

  it('switches to the sign-in state when a mutation says not_staff', async () => {
    setup(makeControl(), {
      stopTeamInstance: vi.fn().mockResolvedValue({ ok: false, error: 'not_staff', message: null }),
    })
    const wrapper = await mountPanel()
    await wrapper.get('[data-test="instance-stop"]').trigger('click')
    await flush()
    expect(wrapper.find('[data-test="staff-sign-in"]').exists()).toBe(true)
    wrapper.unmount()
  })
})

describe('Control page: content', () => {
  it('renders every section, with attacker-controlled strings as text', async () => {
    setup()
    const wrapper = await mountPanel()
    expect(wrapper.get('[data-test="session-state"]').text()).toBe('Session running')
    expect(wrapper.get('[data-test="session-remaining"]').text()).toBe('25:00')
    expect(wrapper.get('[data-test="lifetime-current"]').text()).toBe('15 min')
    expect(wrapper.findAll('[data-test="control-lab"]')).toHaveLength(2)
    expect(wrapper.get('[data-test="control-lab-link"]').attributes('href')).toBe('/labs/price-tag')
    expect(wrapper.findAll('[data-test="control-team"]')).toHaveLength(2)
    expect(wrapper.text()).toContain('NP4X7Q')
    expect(wrapper.get('[data-test="instance-remaining"]').text()).toBe('8:00')
    expect(wrapper.get('[data-test="wrong-answer-text"]').text()).toBe(
      '<script>alert(document.cookie)</script>',
    )
    expect(wrapper.get('[data-test="foreign-by"]').text()).toBe(HOSTILE)
    expect(wrapper.get('[data-test="foreign-owner"]').text()).toBe('Null Pointers')
    expect(wrapper.find('img').exists()).toBe(false)
    expect(wrapper.find('script').exists()).toBe(false)
    expect(wrapper.get('[data-test="admin-link"]').attributes('href')).toBe('/admin/')
    wrapper.unmount()
  })
})

describe('Control page: one section per page', () => {
  it.each([
    ['session', ['session-card', 'lifetime-card']],
    ['labs', ['labs-section']],
    ['teams', ['teams-section']],
    ['instances', ['instances-section']],
    ['answers', ['wrong-section']],
    ['flags', ['foreign-section']],
  ] as const)('shows only the %s section', async (section, expected) => {
    setup(makeControl())
    const wrapper = mountWith(ControlPanel, {
      attachTo: document.body,
      props: { section },
      global: { stubs: { NuxtLink: RouterLink } },
    })
    await flush()
    await flush()
    const all = [
      'session-card',
      'lifetime-card',
      'labs-section',
      'teams-section',
      'instances-section',
      'wrong-section',
      'foreign-section',
    ]
    const shown = all.filter((name) => wrapper.find(`[data-test="${name}"]`).exists())
    expect(shown).toEqual([...expected])
    wrapper.unmount()
  })
})

describe('DateTimeInput', () => {
  it('is one field whose menu holds the date picker and the hour and minute columns', async () => {
    const wrapper = mountWith(DateTimeInput, {
      attachTo: document.body,
      props: { modelValue: '2999-01-02T09:30', label: 'Start' },
    })
    expect(wrapper.findAll('input')).toHaveLength(1)
    const field = wrapper.get('input')
    expect(field.attributes('readonly')).toBeDefined()
    expect((field.element as HTMLInputElement).value).toContain('Jan')

    await field.trigger('click')
    await flush()
    const menu = document.body.querySelector('[data-test="date-time-menu"]') as HTMLElement
    expect(menu.querySelector('.v-date-picker')).not.toBeNull()
    const selected = (column: string) =>
      menu
        .querySelector(`[data-time-column="${column}"] [aria-selected="true"]`)
        ?.textContent?.trim()
    expect([selected('hour'), selected('minute')]).toEqual(['09', '30'])

    const option = (column: string, value: number) =>
      menu.querySelector(
        `[data-time-column="${column}"] [data-time-option="${value}"]`,
      ) as HTMLElement
    option('hour', 14).click()
    await wrapper.setProps({ modelValue: '2999-01-02T14:30' })
    option('minute', 5).click()
    expect(wrapper.emitted('update:modelValue')?.at(-1)).toEqual(['2999-01-02T14:05'])

    await wrapper.setProps({ modelValue: '2999-01-02T14:05' })
    wrapper
      .getComponent({ name: 'VDatePicker' })
      .vm.$emit('update:modelValue', new Date(2999, 2, 9))
    expect(wrapper.emitted('update:modelValue')?.at(-1)).toEqual(['2999-03-09T14:05'])
    wrapper.unmount()
  })
})

describe('Control page: instances per team', () => {
  it('shows the limit and saves a new one', async () => {
    const { services } = setup(makeControl())
    const wrapper = await mountPanel()
    expect(wrapper.get('[data-test="max-instances-current"]').text()).toBe('1')
    await wrapper.get('[data-test="max-instances-input"] input').setValue('3')
    await wrapper.get('[data-test="max-instances-card"]').trigger('submit')
    await flush()
    expect(services.setMaxInstances).toHaveBeenCalledWith(3)
    expect(wrapper.get('[data-test="control-feedback"]').text()).toContain('3 instances')

    for (const bad of ['0', '11', '1.5', '']) {
      await wrapper.get('[data-test="max-instances-input"] input').setValue(bad)
      expect(wrapper.get('[data-test="max-instances-save"]').attributes('disabled')).toBeDefined()
    }
    wrapper.unmount()
  })
})

describe('Control page: leaderboard freeze', () => {
  const freeze = (selector: string) => `[data-test="freeze-${selector}"]`

  it('shows the default, the countdown, and saves another share', async () => {
    const event = { ...makeControl().event, freezesInSeconds: 1080 }
    const { services } = setup(makeControl({ event }))
    const wrapper = await mountPanel()
    expect(wrapper.get(freeze('current')).text()).toBe('90%')
    expect(wrapper.get(freeze('status')).text()).toContain('Freezes in 18:00')
    expect(wrapper.get(freeze('save')).attributes('disabled')).toBeDefined()

    for (const bad of ['0', '100', '7.5', '']) {
      await wrapper.get(`${freeze('input')} input`).setValue(bad)
      expect(wrapper.get(freeze('save')).attributes('disabled')).toBeDefined()
    }
    await wrapper.get(`${freeze('input')} input`).setValue('75')
    await wrapper.get(freeze('card')).trigger('submit')
    await flush()
    expect(services.setLeaderboardFreeze).toHaveBeenCalledWith(75)
    expect(wrapper.get('[data-test="control-feedback"]').text()).toContain('75%')
    wrapper.unmount()
  })

  it('switches it off, and shows it as off', async () => {
    const { services } = setup()
    const wrapper = await mountPanel()
    await wrapper.get(`${freeze('enabled')} input`).setValue(false)
    expect(wrapper.find(freeze('input')).exists()).toBe(false)
    await wrapper.get(freeze('card')).trigger('submit')
    await flush()
    expect(services.setLeaderboardFreeze).toHaveBeenCalledWith(null)
    wrapper.unmount()

    setup(makeControl({ freezePercent: null }))
    const off = await mountPanel()
    expect(off.get(freeze('current')).text()).toBe('Off')
    expect(off.find(freeze('status')).exists()).toBe(false)
    off.unmount()
  })

  it('asks before a change that shows the hidden scores', async () => {
    const event = { ...makeControl().event, remainingSeconds: 200, frozen: true }
    const { services } = setup(makeControl({ event }))
    const wrapper = await mountPanel()
    expect(wrapper.get(freeze('status')).text()).toContain('Frozen now')
    await wrapper.get(`${freeze('enabled')} input`).setValue(false)
    await wrapper.get(freeze('card')).trigger('submit')
    await flush()
    expect(dialog()?.textContent).toContain('every team then sees the current ranking')
    expect(services.setLeaderboardFreeze).not.toHaveBeenCalled()
    await click('[data-test="confirm-ok"]')
    expect(services.setLeaderboardFreeze).toHaveBeenCalledWith(null)
    wrapper.unmount()
  })
})

describe('Control page: solutions on demand', () => {
  it('lets teams open solutions, and stops it', async () => {
    const { services } = setup()
    const wrapper = await mountPanel()
    await wrapper.get('[data-test="on-demand-switch"] input').setValue(true)
    await flush()
    expect(services.setSolutionsOnDemand).toHaveBeenCalledWith(true)
    expect(wrapper.get('[data-test="control-feedback"]').text()).toContain('can now open solutions')
    wrapper.unmount()

    const on = setup(makeControl({ solutionsOnDemand: true }))
    const wrapper2 = await mountPanel()
    await wrapper2.get('[data-test="on-demand-switch"] input').setValue(false)
    await flush()
    expect(on.services.setSolutionsOnDemand).toHaveBeenCalledWith(false)
    wrapper2.unmount()
  })
})

describe('Control page: session actions', () => {
  it('starts with the typed duration', async () => {
    const { services, getSession } = setup(
      makeControl({
        event: { state: 'PENDING', remainingSeconds: null, frozen: false, registeredTeams: 2 },
      }),
    )
    const wrapper = await mountPanel()
    expect(wrapper.find('[data-test="session-pause"]').exists()).toBe(false)
    await wrapper.get('[data-test="session-duration"] input').setValue('45')
    await wrapper.get('[data-test="session-start"]').trigger('click')
    await flush()
    expect(services.eventAction).toHaveBeenCalledWith('START', 45)
    expect(getSession).toHaveBeenCalled()
    expect(services.getControl).toHaveBeenCalledTimes(2)
    expect(wrapper.get('[data-test="control-feedback"]').text()).toContain('Session started')

    await wrapper.get('[data-test="session-duration"] input').setValue('0')
    expect(wrapper.get('[data-test="session-start"]').attributes('disabled')).toBeDefined()
    wrapper.unmount()
  })

  it('accepts a session of any length', async () => {
    const { services } = setup(
      makeControl({
        event: { state: 'PENDING', remainingSeconds: null, frozen: false, registeredTeams: 2 },
      }),
    )
    const wrapper = await mountPanel()
    const week = String(7 * 24 * 60)
    await wrapper.get('[data-test="session-duration"] input').setValue(week)
    expect(wrapper.get('[data-test="session-start"]').attributes('disabled')).toBeUndefined()
    await wrapper.get('[data-test="session-start"]').trigger('click')
    await flush()
    expect(services.eventAction).toHaveBeenCalledWith('START', 7 * 24 * 60)
    wrapper.unmount()
  })

  it('schedules the start at the picked date and time with the typed duration', async () => {
    const { services } = setup(
      makeControl({
        event: { state: 'PENDING', remainingSeconds: null, frozen: false, registeredTeams: 2 },
      }),
    )
    const wrapper = await mountPanel()
    expect(wrapper.find('[data-test="session-scheduled"]').exists()).toBe(false)
    const picker = wrapper.getComponent(DateTimeInput)
    expect(wrapper.get('[data-test="session-start-at"] input').attributes('readonly')).toBeDefined()
    await wrapper.get('[data-test="session-duration"] input').setValue('45')
    await picker.setValue('2999-01-02T09:30')
    await wrapper.get('[data-test="session-schedule"]').trigger('click')
    await flush()
    // The picker is local time; the API gets the same instant as ISO.
    expect(services.eventAction).toHaveBeenCalledWith(
      'SCHEDULE',
      45,
      new Date(2999, 0, 2, 9, 30).toISOString(),
    )
    expect(wrapper.get('[data-test="control-feedback"]').text()).toContain('Start scheduled')

    await picker.setValue('2001-01-02T09:30')
    expect(wrapper.get('[data-test="session-schedule"]').attributes('disabled')).toBeDefined()
    expect(wrapper.text()).toContain('Choose a date and time in the future')
    wrapper.unmount()
  })

  it('shows a scheduled start with its countdown and a cancel button', async () => {
    const { services } = setup(
      makeControl({
        event: {
          state: 'PENDING',
          remainingSeconds: null,
          startsAt: new Date(Date.now() + 125_000).toISOString(),
          startsInSeconds: 125,
          frozen: false,
          registeredTeams: 2,
        },
      }),
    )
    const wrapper = await mountPanel()
    expect(wrapper.get('[data-test="session-scheduled"]').text()).toContain('2:05')
    await wrapper.get('[data-test="session-unschedule"]').trigger('click')
    await flush()
    expect(services.eventAction).toHaveBeenCalledWith('UNSCHEDULE', null)
    wrapper.unmount()
  })

  it('extends a running session by the typed minutes', async () => {
    const { services } = setup(
      makeControl({
        event: { state: 'RUNNING', remainingSeconds: 600, frozen: false, registeredTeams: 2 },
      }),
    )
    const wrapper = await mountPanel()
    await wrapper.get('[data-test="session-extend-by"] input').setValue('15')
    await wrapper.get('[data-test="session-extend"]').trigger('click')
    await flush()
    expect(services.eventAction).toHaveBeenCalledWith('EXTEND', 15)
    expect(wrapper.get('[data-test="control-feedback"]').text()).toContain('Session time updated')

    await wrapper.get('[data-test="session-extend-by"] input').setValue('0')
    expect(wrapper.get('[data-test="session-extend"]').attributes('disabled')).toBeDefined()
    wrapper.unmount()
  })

  it('starts and schedules in days, or without a time limit', async () => {
    const { services } = setup(
      makeControl({
        event: { state: 'PENDING', remainingSeconds: null, frozen: false, registeredTeams: 2 },
      }),
    )
    const wrapper = await mountPanel()
    const unit = () =>
      wrapper
        .findAllComponents(VSelect)
        .find((c) => c.attributes('data-test') === 'session-duration-unit')!
    await wrapper.get('[data-test="session-duration"] input').setValue('3')
    await unit().setValue('days')
    await wrapper.get('[data-test="session-start"]').trigger('click')
    await flush()
    expect(services.eventAction).toHaveBeenLastCalledWith('START', 3 * 24 * 60)

    await unit().setValue('years')
    await wrapper.get('[data-test="session-start"]').trigger('click')
    await flush()
    expect(services.eventAction).toHaveBeenLastCalledWith('START', 3 * 365 * 24 * 60)
    await wrapper.get('[data-test="session-duration"] input').setValue('69')
    expect(wrapper.get('[data-test="session-start"]').attributes('disabled')).toBeDefined()

    await unit().setValue('none')
    expect(wrapper.find('[data-test="session-duration"]').exists()).toBe(false)
    await wrapper.get('[data-test="session-start"]').trigger('click')
    await flush()
    expect(services.eventAction).toHaveBeenLastCalledWith('START', null)
    await wrapper.getComponent(DateTimeInput).setValue('2999-01-02T09:30')
    await wrapper.get('[data-test="session-schedule"]').trigger('click')
    await flush()
    expect(services.eventAction).toHaveBeenLastCalledWith(
      'SCHEDULE',
      null,
      new Date(2999, 0, 2, 9, 30).toISOString(),
    )
    wrapper.unmount()
  })

  it('removes the time limit of a running session, and sets one again', async () => {
    const timed = setup()
    const wrapper = await mountPanel()
    await wrapper.get('[data-test="session-no-limit"]').trigger('click')
    await flush()
    expect(timed.services.eventAction).toHaveBeenCalledWith('NO_LIMIT', null)
    wrapper.unmount()

    const open = setup(
      makeControl({
        event: { state: 'RUNNING', remainingSeconds: null, frozen: false, registeredTeams: 2 },
      }),
    )
    const wrapper2 = await mountPanel()
    expect(wrapper2.get('[data-test="session-remaining"]').text()).toBe('No time limit')
    expect(wrapper2.find('[data-test="session-no-limit"]').exists()).toBe(false)
    expect(wrapper2.get('[data-test="session-extend"]').text()).toBe('Set time limit')
    await wrapper2.get('[data-test="session-extend"]').trigger('click')
    await flush()
    expect(open.services.eventAction).toHaveBeenCalledWith('EXTEND', 10)
    wrapper2.unmount()
  })

  it('asks before removing the time limit while the leaderboard is frozen', async () => {
    const event = { ...makeControl().event, remainingSeconds: 200, frozen: true }
    const { services } = setup(makeControl({ event }))
    const wrapper = await mountPanel()
    await wrapper.get('[data-test="session-no-limit"]').trigger('click')
    await flush()
    expect(dialog()?.textContent).toContain('Show the hidden scores?')
    expect(services.eventAction).not.toHaveBeenCalled()
    await click('[data-test="confirm-ok"]')
    expect(services.eventAction).toHaveBeenCalledWith('NO_LIMIT', null)
    wrapper.unmount()
  })

  it('offers no Extend before the start', async () => {
    setup(
      makeControl({
        event: { state: 'PENDING', remainingSeconds: null, frozen: false, registeredTeams: 2 },
      }),
    )
    const wrapper = await mountPanel()
    expect(wrapper.find('[data-test="session-extend"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('extends an ended session, which reopens it', async () => {
    const { services } = setup(
      makeControl({
        event: { state: 'ENDED', remainingSeconds: 0, frozen: true, registeredTeams: 2 },
      }),
    )
    const wrapper = await mountPanel()
    await wrapper.get('[data-test="session-extend-by"] input').setValue('20')
    await wrapper.get('[data-test="session-extend"]').trigger('click')
    await flush()
    expect(services.eventAction).toHaveBeenCalledWith('EXTEND', 20)
    wrapper.unmount()
  })

  it('offers no Start once the session ended (the backend needs a reset first)', async () => {
    setup(
      makeControl({
        event: { state: 'ENDED', remainingSeconds: 0, frozen: true, registeredTeams: 2 },
      }),
    )
    const wrapper = await mountPanel()
    expect(wrapper.find('[data-test="session-start"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="session-reset"]').exists()).toBe(true)
    wrapper.unmount()
  })

  it('pauses and resumes without confirmation', async () => {
    const { services } = setup()
    const wrapper = await mountPanel()
    await wrapper.get('[data-test="session-pause"]').trigger('click')
    await flush()
    expect(services.eventAction).toHaveBeenCalledWith('PAUSE', null)
    wrapper.unmount()

    const paused = setup(
      makeControl({
        event: { state: 'PAUSED', remainingSeconds: 600, frozen: false, registeredTeams: 2 },
      }),
    )
    const wrapper2 = await mountPanel()
    await wrapper2.get('[data-test="session-resume"]').trigger('click')
    await flush()
    expect(paused.services.eventAction).toHaveBeenCalledWith('RESUME', null)
    wrapper2.unmount()
  })

  it('ends the session only after confirmation', async () => {
    const { services } = setup()
    const wrapper = await mountPanel()
    await wrapper.get('[data-test="session-end"]').trigger('click')
    await flush()
    expect(dialog()?.textContent).toContain('End the session?')
    await click('[data-test="confirm-cancel"]')
    expect(services.eventAction).not.toHaveBeenCalled()

    await wrapper.get('[data-test="session-end"]').trigger('click')
    await flush()
    await click('[data-test="confirm-ok"]')
    expect(services.eventAction).toHaveBeenCalledWith('END', null)
    wrapper.unmount()
  })

  it('resets only after the confirmation word is typed', async () => {
    const { services } = setup()
    const wrapper = await mountPanel()
    await wrapper.get('[data-test="session-reset"]').trigger('click')
    await flush()
    expect(dialog()?.textContent).toContain('including a frozen scoreboard')
    const ok = () => document.body.querySelector('[data-test="confirm-ok"]') as HTMLButtonElement
    expect(ok().disabled).toBe(true)
    await click('[data-test="confirm-ok"]')
    expect(services.eventAction).not.toHaveBeenCalled()

    const input = document.body.querySelector(
      '[data-test="confirm-typed"] input',
    ) as HTMLInputElement
    input.value = 'reset'
    input.dispatchEvent(new Event('input'))
    await flush()
    expect(ok().disabled).toBe(true)
    input.value = 'RESET'
    input.dispatchEvent(new Event('input'))
    await flush()
    expect(ok().disabled).toBe(false)
    await click('[data-test="confirm-ok"]')
    expect(services.eventAction).toHaveBeenCalledWith('RESET', null)
    wrapper.unmount()
  })
})

describe('Control page: labs, lifetime, teams, instances, answers', () => {
  it('toggles a lab and its solution, and applies presets', async () => {
    const { services } = setup()
    const wrapper = await mountPanel()
    const helpdesk = wrapper.get('[data-test="control-lab"][data-slug="helpdesk"]')
    await helpdesk.get('[data-test="lab-enabled"] input').setValue(true)
    await flush()
    expect(services.setLabEnabled).toHaveBeenCalledWith('helpdesk', true)
    expect(wrapper.get('[data-test="control-feedback"]').text()).toContain('helpdesk is open')

    const priceTag = wrapper.get('[data-test="control-lab"][data-slug="price-tag"]')
    await priceTag.get('[data-test="lab-revealed"] input').setValue(true)
    await flush()
    expect(services.setSolutionRevealed).toHaveBeenCalledWith('price-tag', true)

    expect(wrapper.find('[data-test="preset-session1"]').exists()).toBe(false)
    await wrapper.get('[data-test="preset-all"]').trigger('click')
    await flush()
    expect(services.applyLabPreset).toHaveBeenCalledWith('all')
    await wrapper.get('[data-test="preset-none"]').trigger('click')
    await flush()
    expect(services.applyLabPreset).toHaveBeenCalledWith('none')
    wrapper.unmount()
  })

  it('saves the default lifetime', async () => {
    const { services } = setup()
    const wrapper = await mountPanel()
    const input = wrapper.get('[data-test="lifetime-input"] input')
    expect((input.element as HTMLInputElement).value).toBe('15')
    await input.setValue('20')
    await wrapper.get('[data-test="lifetime-card"]').trigger('submit')
    await flush()
    expect(services.setDefaultLifetime).toHaveBeenCalledWith(20)
    await input.setValue('2')
    expect(wrapper.get('[data-test="lifetime-save"]').attributes('disabled')).toBeDefined()
    wrapper.unmount()
  })

  it('deletes a team after confirmation, showing its name as text', async () => {
    const { services } = setup()
    const wrapper = await mountPanel()
    await wrapper.findAll('[data-test="team-delete"]')[1]!.trigger('click')
    await flush()
    const detail = document.body.querySelector('[data-test="confirm-detail"]')!
    expect(detail.textContent).toBe(HOSTILE)
    expect(dialog()!.querySelector('img')).toBeNull()
    await click('[data-test="confirm-cancel"]')
    expect(services.deleteTeam).not.toHaveBeenCalled()

    await wrapper.findAll('[data-test="team-delete"]')[1]!.trigger('click')
    await flush()
    await click('[data-test="confirm-ok"]')
    expect(services.deleteTeam).toHaveBeenCalledWith(6)
    wrapper.unmount()
  })

  it('stops a team instance', async () => {
    const { services } = setup()
    const wrapper = await mountPanel()
    await wrapper.get('[data-test="instance-stop"]').trigger('click')
    await flush()
    expect(services.stopTeamInstance).toHaveBeenCalledWith('notes', 6)
    wrapper.unmount()
  })

  it('accepts a wrong answer after confirmation', async () => {
    const { services } = setup()
    const wrapper = await mountPanel()
    await wrapper.get('[data-test="wrong-accept"]').trigger('click')
    await flush()
    expect(dialog()?.textContent).toContain('given 4 times')
    expect(document.body.querySelector('[data-test="confirm-detail"]')!.textContent).toBe(
      '<script>alert(document.cookie)</script>',
    )
    expect(services.acceptAnswer).not.toHaveBeenCalled()
    await click('[data-test="confirm-ok"]')
    expect(services.acceptAnswer).toHaveBeenCalledWith(
      'price-tag:main:q0',
      '<script>alert(document.cookie)</script>',
    )
    expect(wrapper.get('[data-test="control-feedback"]').text()).toContain('regraded')
    wrapper.unmount()
  })
})

describe('Control page: errors', () => {
  it('shows the server message, then the translated code, then a generic text', async () => {
    const setLabEnabled = vi
      .fn()
      .mockResolvedValueOnce({ ok: false, error: 'unknown_lab', message: 'Lab gone from disk.' })
      .mockResolvedValueOnce({ ok: false, error: 'unknown_lab', message: null })
      .mockResolvedValueOnce({ ok: false, error: 'weird_code', message: null })
      .mockRejectedValueOnce(new ApiError('Network Error', 'network'))
    const { services } = setup(makeControl(), { setLabEnabled })
    const wrapper = await mountPanel()
    const toggle = async () => {
      await wrapper
        .get('[data-test="control-lab"][data-slug="price-tag"] [data-test="lab-enabled"] input')
        .setValue(false)
      await flush()
      return wrapper.get('[data-test="control-feedback"]')
    }
    let alert = await toggle()
    expect(alert.attributes('data-type')).toBe('error')
    expect(alert.text()).toContain('Lab gone from disk.')
    expect((await toggle()).text()).toContain('That lab no longer exists.')
    expect((await toggle()).text()).toContain('That did not go through')
    alert = await toggle()
    expect(alert.text()).toContain('Could not reach the server')
    // The switch shows the server state again after each failure.
    const input = wrapper.get(
      '[data-test="control-lab"][data-slug="price-tag"] [data-test="lab-enabled"] input',
    )
    expect((input.element as HTMLInputElement).checked).toBe(true)
    expect(setLabEnabled).toHaveBeenCalledTimes(4)
    // Failures do not reload the page data.
    expect(services.getControl).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })
})
