/** Segment-safe route matching for the navigation drawer. */

export interface NavTarget {
  to: string
  /** Extra path prefixes that also activate the item, for example '/labs' for the Labs item at '/'. */
  match?: string[]
}

/** Drops the query string, the hash and any trailing slash (except for the root path). */
export function normalizePath(path: string | null | undefined): string {
  if (!path) return '/'
  let clean = path.split(/[?#]/)[0] || '/'
  if (!clean.startsWith('/')) clean = `/${clean}`
  clean = clean.replace(/\/{2,}/g, '/')
  if (clean.length > 1) clean = clean.replace(/\/+$/, '')
  return clean || '/'
}

/**
 * True when `current` is `target` or a page below it, on segment boundaries:
 * '/labs/price-tag' matches '/labs', '/labsx' does not, and '/' matches only itself.
 */
export function isPathActive(current: string | null | undefined, target: string): boolean {
  const cur = normalizePath(current)
  const tgt = normalizePath(target)
  if (tgt === '/') return cur === '/'
  return cur === tgt || cur.startsWith(`${tgt}/`)
}

export function isNavItemActive(current: string | null | undefined, item: NavTarget): boolean {
  return [item.to, ...(item.match ?? [])].some((target) => isPathActive(current, target))
}
