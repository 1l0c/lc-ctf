import { describe, expect, it } from 'vitest'
import { isNavItemActive, isPathActive, normalizePath } from '~/utils/routeMatch'
import { NAV_SECTIONS, visibleSections } from '~/utils/navigation'

describe('normalizePath', () => {
  it('strips query, hash and trailing slashes', () => {
    expect(normalizePath('/labs/price-tag/?x=1#top')).toBe('/labs/price-tag')
    expect(normalizePath('/')).toBe('/')
    expect(normalizePath('')).toBe('/')
    expect(normalizePath('//leaderboard//')).toBe('/leaderboard')
  })
})

describe('isPathActive (segment-safe)', () => {
  it('matches the exact path and pages below it', () => {
    expect(isPathActive('/leaderboard', '/leaderboard')).toBe(true)
    expect(isPathActive('/leaderboard/projector', '/leaderboard')).toBe(true)
    expect(isPathActive('/leaderboard/', '/leaderboard')).toBe(true)
  })

  it('does not match a sibling sharing a prefix', () => {
    expect(isPathActive('/leaderboards', '/leaderboard')).toBe(false)
    expect(isPathActive('/labsx/a', '/labs')).toBe(false)
    expect(isPathActive('/toolbox-old', '/toolbox')).toBe(false)
  })

  it('does not match a segment inside another path', () => {
    expect(isPathActive('/control/labs', '/labs')).toBe(false)
  })

  it('treats the root as exact only', () => {
    expect(isPathActive('/', '/')).toBe(true)
    expect(isPathActive('/leaderboard', '/')).toBe(false)
  })
})

describe('isNavItemActive', () => {
  const labs = NAV_SECTIONS[0]!.items.find((item) => item.key === 'labs')!

  it('activates Labs on / and on lab pages', () => {
    expect(isNavItemActive('/', labs)).toBe(true)
    expect(isNavItemActive('/labs/price-tag', labs)).toBe(true)
    expect(isNavItemActive('/leaderboard', labs)).toBe(false)
  })

  it('hides the facilitator section from teams', () => {
    expect(visibleSections(false).map((s) => s.key)).not.toContain('facilitator')
    expect(visibleSections(true).map((s) => s.key)).toContain('facilitator')
  })
})
