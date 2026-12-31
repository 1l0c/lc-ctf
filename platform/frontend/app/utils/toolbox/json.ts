// JSON formatter: pretty-print or minify, with the parser's error position.

export type JsonResult = { ok: true; output: string } | { ok: false; message: string }

export function formatJson(input: string, indent: number | 'minify' = 2): JsonResult {
  if (!input.trim()) return { ok: true, output: '' }
  try {
    const value: unknown = JSON.parse(input)
    return {
      ok: true,
      output: indent === 'minify' ? JSON.stringify(value) : JSON.stringify(value, null, indent),
    }
  } catch (err) {
    return { ok: false, message: err instanceof Error ? err.message : String(err) }
  }
}
