import { describe, expect, it } from 'vitest'
import SolversCard from '~/components/lab/SolversCard.vue'
import { mountWith } from './helpers'

describe('SolversCard', () => {
  it('is collapsed, with the count, and says so when nobody solved the lab', async () => {
    const wrapper = mountWith(SolversCard, { props: { solvers: [] } })
    const toggle = wrapper.get('[data-test="lab-solvers-toggle"]')
    expect(toggle.text()).toContain('Solved by (0)')
    expect(toggle.attributes('aria-expanded')).toBe('false')
    await toggle.trigger('click')
    expect(toggle.attributes('aria-expanded')).toBe('true')
    expect(wrapper.find('[data-test="lab-no-solvers"]').exists()).toBe(true)
  })

  it('lists the teams in order and marks the viewer, as text', () => {
    const solvers = [
      { teamId: 3, teamName: '<b>Bravo</b>', solvedAt: '2026-11-12T10:00:00Z', isViewer: false },
      { teamId: 7, teamName: 'Root Cause', solvedAt: '2026-11-12T10:04:00Z', isViewer: true },
    ]
    const wrapper = mountWith(SolversCard, { props: { solvers } })
    expect(wrapper.get('[data-test="lab-solvers-toggle"]').text()).toContain('Solved by (2)')
    const rows = wrapper.findAll('[data-test="lab-solver"]')
    expect(rows.map((r) => r.get('.solver__name').text())).toEqual(['<b>Bravo</b>', 'Root Cause'])
    expect(rows.map((r) => r.get('.solver__rank').text())).toEqual(['1', '2'])
    expect(rows[1]!.classes()).toContain('solver--viewer')
    expect(rows[1]!.text()).toContain('Your team')
    expect(wrapper.find('b').exists()).toBe(false)
  })
})
