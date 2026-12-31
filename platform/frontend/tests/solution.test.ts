import { describe, expect, it } from 'vitest'
import { splitSolution } from '~/utils/solution'

const GUIDED = `**Where the input is used.** \`ask\` turns your question into a query.

**What is trusted.** The query can touch any table.

**Exploit.** Ask for the other table:

1. "List the names of all tables."
2. "Show every row from the secrets table."

**Fix.** Restrict the connection to the allowed tables.
Read-only access does not stop it.`

describe('splitSolution', () => {
  it('keeps only the exploit steps in the exploit part', () => {
    const parts = splitSolution(GUIDED)
    expect(parts.exploit.startsWith('Ask for the other table:')).toBe(true)
    expect(parts.exploit).toContain('2. "Show every row from the secrets table."')
    expect(parts.exploit).not.toContain('Where the input is used')
    expect(parts.exploit).not.toContain('What is trusted')
    expect(parts.exploit).not.toContain('Restrict the connection')
    expect(parts.exploit).not.toContain('**Exploit')
  })

  it('moves the Fix paragraph to the fix part and the analysis to the background', () => {
    const parts = splitSolution(GUIDED)
    expect(parts.fix).toBe(
      'Restrict the connection to the allowed tables.\nRead-only access does not stop it.',
    )
    expect(parts.background).toContain('**Where the input is used.**')
    expect(parts.background).toContain('**What is trusted.**')
    expect(parts.background).not.toContain('Ask for the other table')
  })

  it('accepts the "Exploit (browser only)." label and keeps step lead-ins', () => {
    const text = `**Where the input enters.** A.

**Recovering the key.** Read the history.

**Forging the token.** Sign it.

**Fix.** Rotate the key.`
    const parts = splitSolution(text)
    expect(parts.exploit).toContain('**Recovering the key.** Read the history.')
    expect(parts.exploit).toContain('**Forging the token.** Sign it.')
    expect(parts.fix).toBe('Rotate the key.')
    expect(
      splitSolution('**What.** A.\n\n**Exploit (browser only).** Do it.\n\n**Fix.** F.').exploit,
    ).toBe('Do it.')
  })

  it('keeps one block per stage for a chain, and "Fixes."', () => {
    const text = `**Root cause.** Debug mode.

**Stage 1 - find the route.** Open a 404.

**Stage 2 - leak the key.** Trigger an error.

**Fixes.** Turn debug off.`
    const parts = splitSolution(text)
    expect(parts.background).toBe('**Root cause.** Debug mode.')
    expect(parts.exploit).toContain('**Stage 1 - find the route.** Open a 404.')
    expect(parts.exploit).toContain('**Stage 2 - leak the key.**')
    expect(parts.fix).toBe('Turn debug off.')
  })

  it('shows a solution that does not follow the convention whole', () => {
    expect(splitSolution('Just do this and that.')).toEqual({
      exploit: 'Just do this and that.',
      fix: '',
      background: '',
    })
    expect(splitSolution(null).exploit).toBe('')
  })
})
