/** Parses a unified diff into lines for display. The text is never interpreted as HTML. */
export type DiffLineType = 'add' | 'del' | 'ctx' | 'hunk' | 'meta'

export interface DiffLine {
  type: DiffLineType
  /** The line without its leading marker (+, - or space). Hunk and meta lines keep their text. */
  text: string
  oldNo: number | null
  newNo: number | null
}

const HUNK_RE = /^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/

export function parseUnifiedDiff(diff: string): DiffLine[] {
  const lines = diff.replace(/\r\n?/g, '\n').replace(/\n$/, '').split('\n')
  const out: DiffLine[] = []
  let oldNo: number | null = null
  let newNo: number | null = null

  for (const raw of lines) {
    const hunk = HUNK_RE.exec(raw)
    if (hunk) {
      oldNo = Number(hunk[1])
      newNo = Number(hunk[2])
      out.push({ type: 'hunk', text: raw, oldNo: null, newNo: null })
    } else if (
      raw.startsWith('+++') ||
      raw.startsWith('---') ||
      raw.startsWith('diff ') ||
      raw.startsWith('index ') ||
      raw.startsWith('\\')
    ) {
      out.push({ type: 'meta', text: raw, oldNo: null, newNo: null })
    } else if (raw.startsWith('+')) {
      out.push({ type: 'add', text: raw.slice(1), oldNo: null, newNo })
      if (newNo != null) newNo++
    } else if (raw.startsWith('-')) {
      out.push({ type: 'del', text: raw.slice(1), oldNo, newNo: null })
      if (oldNo != null) oldNo++
    } else {
      out.push({ type: 'ctx', text: raw.startsWith(' ') ? raw.slice(1) : raw, oldNo, newNo })
      if (oldNo != null) oldNo++
      if (newNo != null) newNo++
    }
  }
  return out
}
