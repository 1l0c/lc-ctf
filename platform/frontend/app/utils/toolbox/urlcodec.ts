// URL percent-encoding (UTF-8), the way query strings and form bodies use it.

export class UrlDecodeError extends Error {
  constructor() {
    super('bad_escape')
    this.name = 'UrlDecodeError'
  }
}

export interface UrlCodecOptions {
  /** Form encoding (application/x-www-form-urlencoded): a space is "+". */
  plusForSpace?: boolean
}

/** Encodes every character except A-Z a-z 0-9 - _ . ! ~ * ' ( ). */
export function urlEncode(text: string, options: UrlCodecOptions = {}): string {
  const out = encodeURIComponent(text)
  return options.plusForSpace ? out.replace(/%20/g, '+') : out
}

/** Decodes %XX escapes (UTF-8). Throws UrlDecodeError on a malformed or non-UTF-8 escape. */
export function urlDecode(text: string, options: UrlCodecOptions = {}): string {
  const input = options.plusForSpace ? text.replace(/\+/g, ' ') : text
  try {
    return decodeURIComponent(input)
  } catch {
    throw new UrlDecodeError()
  }
}
