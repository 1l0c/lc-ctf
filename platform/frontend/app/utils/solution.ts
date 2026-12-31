/**
 * Splits a lab's solution text into the parts the solution card shows separately.
 *
 * Solutions in lab.toml are written as paragraphs that open with a bold lead-in:
 * some analysis ("Where the input enters.", "What is trusted."), then the exploit
 * ("Exploit.", or one lead-in per stage or step), then "Fix.".
 */

export interface SolutionParts {
  /** The exploit steps only. */
  exploit: string
  /** The closing "Fix." paragraph, without its label. */
  fix: string
  /** The analysis that comes before the exploit (not shown in the Exploit section). */
  background: string
}

const LEAD = /^\*\*([^*\n]+?)\*\*[ \t]*/
const EXPLOIT_START = /^(exploit|stage\b|step\b|recovering|forging|reaching)/i
const FIX_START = /^fix(es)?\b/i
const EXPLOIT_LABEL = /^exploit\b[^*]*$/i

interface Block {
  lead: string | null
  text: string
}

function blocks(source: string): Block[] {
  const out: Block[] = []
  for (const line of source.replace(/\r\n/g, '\n').split('\n')) {
    const lead = LEAD.exec(line)?.[1] ?? null
    const last = out[out.length - 1]
    if (lead !== null || !last) out.push({ lead, text: line })
    else last.text += `\n${line}`
  }
  return out
}

/** Drops the bold label a block opens with ("**Fix.** Use the ORM" becomes "Use the ORM"). */
const withoutLabel = (text: string) => text.replace(LEAD, '')

export function splitSolution(source: string | null | undefined): SolutionParts {
  const all = blocks(source ?? '')
  const firstExploit = all.findIndex((b) => b.lead !== null && EXPLOIT_START.test(b.lead))
  // A solution that does not follow the convention is shown whole, as the exploit.
  if (firstExploit === -1) return { exploit: (source ?? '').trim(), fix: '', background: '' }

  const background: string[] = []
  const exploit: string[] = []
  const fix: string[] = []
  all.forEach((block, index) => {
    if (block.lead !== null && FIX_START.test(block.lead)) fix.push(withoutLabel(block.text))
    else if (index < firstExploit) background.push(block.text)
    else if (block.lead !== null && EXPLOIT_LABEL.test(block.lead.replace(/\.$/, '')))
      exploit.push(withoutLabel(block.text))
    else exploit.push(block.text)
  })
  const join = (parts: string[]) => parts.join('\n').trim()
  return { exploit: join(exploit), fix: join(fix), background: join(background) }
}
