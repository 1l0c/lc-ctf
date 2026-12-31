// Unix timestamp <-> date conversions.

export interface TimestampInfo {
  /** Whole seconds since the epoch. */
  seconds: number
  milliseconds: number
  /** ISO 8601 in UTC, for example 2026-11-12T09:30:00.000Z. */
  iso: string
  /** The viewer's local time, in the browser's format. */
  local: string
  /** True when the input was read as milliseconds (13 digits or more). */
  fromMilliseconds: boolean
}

// Dates the JavaScript Date object can represent (±8.64e15 ms).
const MAX_MS = 8.64e15

function info(ms: number, fromMilliseconds: boolean, locale?: string): TimestampInfo | null {
  if (!Number.isFinite(ms) || Math.abs(ms) > MAX_MS) return null
  const date = new Date(ms)
  return {
    seconds: Math.floor(ms / 1000),
    milliseconds: ms,
    iso: date.toISOString(),
    local: date.toLocaleString(locale),
    fromMilliseconds,
  }
}

/**
 * Reads a Unix timestamp in seconds (fractions allowed) or milliseconds. Values with 13 or
 * more integer digits are taken as milliseconds. Returns null for anything else.
 */
export function parseTimestamp(input: string, locale?: string): TimestampInfo | null {
  const text = input.trim()
  if (!/^-?\d+(\.\d+)?$/.test(text)) return null
  const digits = text.replace(/^-/, '').split('.')[0]!.length
  const value = Number(text)
  const fromMilliseconds = digits >= 13
  return info(
    fromMilliseconds ? Math.round(value) : Math.round(value * 1000),
    fromMilliseconds,
    locale,
  )
}

/** Reads a date string (ISO 8601 or anything Date.parse accepts). Returns null when invalid. */
export function parseDate(input: string, locale?: string): TimestampInfo | null {
  const text = input.trim()
  if (!text) return null
  const ms = Date.parse(text)
  if (Number.isNaN(ms)) return null
  return info(ms, false, locale)
}

export function nowTimestamp(locale?: string): TimestampInfo {
  return info(Date.now(), false, locale)!
}
