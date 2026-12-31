/**
 * Formats a number of seconds as m:ss, h:mm:ss from one hour, "2d 03:04:05" from one day, or
 * "1y 2d 03:04:05" from one year (365 days).
 */
export function formatDuration(totalSeconds: number | null | undefined): string {
  if (totalSeconds == null || !Number.isFinite(totalSeconds)) return '--:--'
  const s = Math.max(0, Math.floor(totalSeconds))
  const years = Math.floor(s / (365 * 86400))
  const days = Math.floor(s / 86400) % 365
  const hours = Math.floor((s % 86400) / 3600)
  const minutes = Math.floor((s % 3600) / 60)
  const seconds = s % 60
  const pad = (n: number) => String(n).padStart(2, '0')
  if (years > 0 || days > 0) {
    const date = [years && `${years}y`, days && `${days}d`].filter(Boolean).join(' ')
    return `${date} ${pad(hours)}:${pad(minutes)}:${pad(seconds)}`
  }
  return hours > 0 ? `${hours}:${pad(minutes)}:${pad(seconds)}` : `${minutes}:${pad(seconds)}`
}

function parse(iso: string | null | undefined): Date | null {
  if (!iso) return null
  const date = new Date(iso)
  return Number.isNaN(date.getTime()) ? null : date
}

/** Local time of day (HH:MM:SS) of an ISO timestamp, or null when missing or invalid. */
export function formatClock(iso: string | null | undefined, locale?: string): string | null {
  const date = parse(iso)
  return date
    ? date.toLocaleTimeString(locale, { hour: '2-digit', minute: '2-digit', second: '2-digit' })
    : null
}

/** Short local date and time (for example "12 Nov, 14:02"), or null when missing or invalid. */
export function formatDateTime(iso: string | null | undefined, locale?: string): string | null {
  const date = parse(iso)
  return date
    ? date.toLocaleString(locale, {
        day: 'numeric',
        month: 'short',
        hour: '2-digit',
        minute: '2-digit',
      })
    : null
}

/** Value for an `<input type="datetime-local">`: local wall-clock time, to the minute. */
export function toLocalInputValue(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, '0')
  return (
    `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}` +
    `T${pad(date.getHours())}:${pad(date.getMinutes())}`
  )
}

/** Reads an `<input type="datetime-local">` value as local time; null when it is not a date. */
export function parseLocalInputValue(value: string | null | undefined): Date | null {
  if (!value || !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(value)) return null
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? null : date
}
