import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { splitSolution } from '~/utils/solution'

// The real labs' solution texts: each must split into an exploit and a fix, with nothing of
// the analysis or the fix left in the exploit part.
const LABS = join(__dirname, '..', '..', '..', 'labs')

function solutionOf(slug: string): string | null {
  const text = readFileSync(join(LABS, slug, 'lab.toml'), 'utf8')
  const match = /^solution = """\n?([\s\S]*?)"""/m.exec(text)
  return match ? match[1]! : null
}

const slugs = readdirSync(LABS).filter((name) => {
  try {
    return solutionOf(name) !== null
  } catch {
    return false
  }
})

describe('splitSolution on the real labs', () => {
  it('finds the labs', () => {
    expect(slugs.length).toBeGreaterThanOrEqual(25)
  })

  it.each(slugs)('%s splits into an exploit and a fix', (slug) => {
    const parts = splitSolution(solutionOf(slug))
    expect(parts.exploit.length).toBeGreaterThan(40)
    expect(parts.fix.length).toBeGreaterThan(20)
    expect(parts.exploit).not.toMatch(/^\*\*Fix(es)?\b/m)
    expect(parts.exploit).not.toMatch(/^\*\*(Where|What is|Who can|Root cause)/m)
    expect(parts.fix).not.toMatch(/^\*\*/)
  })
})
