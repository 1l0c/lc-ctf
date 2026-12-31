import { afterEach, describe, expect, it, vi } from 'vitest'
import LeaderboardBoard from '~/components/leaderboard/LeaderboardBoard.vue'
import LeaderboardTable from '~/components/leaderboard/LeaderboardTable.vue'
import { setServices } from '~/services'
import type { Leaderboard, LeaderboardRow } from '~/graphql/types'
import { fakeServices, flush, mountWith } from './helpers'

function row(overrides: Partial<LeaderboardRow>): LeaderboardRow {
  return {
    rank: 1,
    teamId: 1,
    teamName: 'Null Pointers',
    score: 1240,
    flags: 3,
    fixes: 2,
    hints: 1,
    lastFlagAt: '2026-11-12T09:30:00Z',
    isViewer: false,
    ...overrides,
  }
}

const ROWS: LeaderboardRow[] = [
  row({}),
  row({ rank: 2, teamId: 2, teamName: 'Root Cause', score: 980, isViewer: true }),
  row({
    rank: 3,
    teamId: 6,
    teamName: '<img src=x onerror=alert(1)>',
    score: 150,
    flags: 0,
    lastFlagAt: null,
  }),
]

function board(overrides: Partial<Leaderboard> = {}): Leaderboard {
  return {
    frozen: false,
    rows: ROWS,
    labs: [
      { slug: 'price-tag', title: 'Price tag', stages: [{ key: 'main', value: 489, solves: 1 }] },
      {
        slug: 'helpdesk',
        title: 'Helpdesk',
        stages: [
          { key: 'login', value: 500, solves: 0 },
          { key: 'tickets', value: 456, solves: 2 },
        ],
      },
    ],
    ...overrides,
  }
}

afterEach(() => {
  setServices(null)
  document.body.innerHTML = ''
  vi.useRealTimers()
})

describe('LeaderboardTable', () => {
  it('shows the rows in the server order with every column', () => {
    const wrapper = mountWith(LeaderboardTable, { props: { rows: ROWS } })
    const rows = wrapper.findAll('[data-test="leaderboard-row"]')
    expect(rows.map((r) => r.get('[data-test="row-rank"]').text())).toEqual(['1', '2', '3'])
    expect(rows.map((r) => r.get('[data-test="row-team"]').text())).toEqual([
      'Null Pointers',
      'Root Cause',
      '<img src=x onerror=alert(1)>',
    ])
    expect(rows[0]!.get('[data-test="row-score"]').text()).toBe('1240')
    expect(rows[0]!.get('[data-test="row-flags"]').text()).toBe('3')
    expect(rows[0]!.get('[data-test="row-fixes"]').text()).toBe('2')
    expect(rows[0]!.get('[data-test="row-hints"]').text()).toBe('1')
    expect(rows[0]!.get('[data-test="row-last-flag"]').text()).toMatch(/\d{1,2}:\d{2}:\d{2}/)
    expect(rows[2]!.get('[data-test="row-last-flag"]').text()).toBe('—')
    const headers = wrapper.findAll('th').map((th) => th.text())
    expect(headers).toEqual(['Rank', 'Team', 'Score', 'Flags', 'Fixes', 'Hints', 'Last flag'])
  })

  it('highlights only the viewer’s team', () => {
    const wrapper = mountWith(LeaderboardTable, { props: { rows: ROWS } })
    const rows = wrapper.findAll('[data-test="leaderboard-row"]')
    expect(rows.map((r) => r.classes().includes('is-viewer'))).toEqual([false, true, false])
    expect(rows[1]!.attributes('aria-current')).toBe('true')
    expect(rows[1]!.find('[data-test="row-you"]').exists()).toBe(true)
    expect(wrapper.findAll('[data-test="row-you"]')).toHaveLength(1)
  })

  it('renders a hostile team name as text', () => {
    const wrapper = mountWith(LeaderboardTable, { props: { rows: ROWS } })
    expect(wrapper.find('img').exists()).toBe(false)
    expect(wrapper.html()).toContain('&lt;img src=x onerror=alert(1)&gt;')
  })
})

describe('LeaderboardBoard', () => {
  it('loads the leaderboard and polls it every interval', async () => {
    vi.useFakeTimers()
    const getLeaderboard = vi.fn().mockResolvedValue(board())
    fakeServices({ leaderboard: { getLeaderboard } })
    const wrapper = mountWith(LeaderboardBoard, { props: { pollIntervalMs: 5000 } })
    await vi.advanceTimersByTimeAsync(0)
    expect(getLeaderboard).toHaveBeenCalledTimes(1)
    expect(wrapper.findAll('[data-test="leaderboard-row"]')).toHaveLength(3)
    expect(wrapper.find('[data-test="frozen-banner"]').exists()).toBe(false)

    getLeaderboard.mockResolvedValue(board({ rows: [row({})] }))
    await vi.advanceTimersByTimeAsync(5000)
    expect(getLeaderboard).toHaveBeenCalledTimes(2)
    expect(wrapper.findAll('[data-test="leaderboard-row"]')).toHaveLength(1)
    wrapper.unmount()
  })

  it('shows the frozen banner when the scoreboard is frozen', async () => {
    fakeServices({
      leaderboard: { getLeaderboard: vi.fn().mockResolvedValue(board({ frozen: true })) },
    })
    const wrapper = mountWith(LeaderboardBoard)
    await flush()
    expect(wrapper.get('[data-test="frozen-banner"]').text()).toContain('final results')
    wrapper.unmount()

    // Frozen near the end: teams keep playing, so it must not read as final.
    const live = board({ frozen: true, frozenAt: '2026-11-12T10:54:00Z' })
    fakeServices({ leaderboard: { getLeaderboard: vi.fn().mockResolvedValue(live) } })
    const running = mountWith(LeaderboardBoard)
    await flush()
    const text = running.get('[data-test="frozen-banner"]').text()
    expect(text).toContain('your points still count')
    expect(text).not.toContain('final results')
    running.unmount()
    wrapper.unmount()
  })

  it('switches to projector mode', async () => {
    fakeServices({ leaderboard: { getLeaderboard: vi.fn().mockResolvedValue(board()) } })
    const wrapper = mountWith(LeaderboardBoard, { props: { projector: false } })
    await flush()
    expect(wrapper.get('[data-test="leaderboard-page"]').attributes('data-projector')).toBe('off')
    await wrapper.get('[data-test="projector-toggle"]').trigger('click')
    expect(wrapper.emitted('toggle-projector')).toEqual([[true]])

    await wrapper.setProps({ projector: true })
    const page = wrapper.get('[data-test="leaderboard-page"]')
    expect(page.classes()).toContain('leaderboard-page--projector')
    expect(wrapper.find('.leaderboard--projector').exists()).toBe(true)
    expect(wrapper.get('[data-test="projector-toggle"]').text()).toContain('Exit')
    await wrapper.get('[data-test="projector-toggle"]').trigger('click')
    expect(wrapper.emitted('toggle-projector')![1]).toEqual([false])
    wrapper.unmount()
  })

  it('shows an error state when the first load fails, and an empty state without teams', async () => {
    const getLeaderboard = vi.fn().mockRejectedValue(new Error('down'))
    fakeServices({ leaderboard: { getLeaderboard } })
    const failed = mountWith(LeaderboardBoard)
    await flush()
    expect(failed.find('[data-test="leaderboard-error"]').exists()).toBe(true)
    failed.unmount()

    getLeaderboard.mockResolvedValue(board({ rows: [], labs: [] }))
    const empty = mountWith(LeaderboardBoard)
    await flush()
    expect(empty.text()).toContain('No teams yet')
    empty.unmount()
  })
})
