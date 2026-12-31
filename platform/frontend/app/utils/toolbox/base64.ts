// Base64 (RFC 4648) without btoa/atob, so it is UTF-8 safe and works on raw bytes.
import { utf8Decode, utf8Encode } from './bytes'

const STD = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/'
const URL_SAFE = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_'

const LOOKUP: Record<string, number> = {}
for (let i = 0; i < 64; i++) {
  LOOKUP[STD[i]!] = i
  LOOKUP[URL_SAFE[i]!] = i
}

export class Base64Error extends Error {
  constructor(
    public readonly code: 'bad_char' | 'bad_length',
    public readonly position?: number,
  ) {
    super(code)
    this.name = 'Base64Error'
  }
}

export interface Base64EncodeOptions {
  /** Use the URL-safe alphabet (- and _) and drop the padding, as in JWTs. */
  urlSafe?: boolean
}

export function base64EncodeBytes(bytes: Uint8Array, options: Base64EncodeOptions = {}): string {
  const alphabet = options.urlSafe ? URL_SAFE : STD
  let out = ''
  for (let i = 0; i < bytes.length; i += 3) {
    const a = bytes[i]!
    const b = bytes[i + 1]
    const c = bytes[i + 2]
    const n = (a << 16) | ((b ?? 0) << 8) | (c ?? 0)
    out += alphabet[(n >> 18) & 63]! + alphabet[(n >> 12) & 63]!
    out += b === undefined ? '=' : alphabet[(n >> 6) & 63]!
    out += c === undefined ? '=' : alphabet[n & 63]!
  }
  return options.urlSafe ? out.replace(/=+$/, '') : out
}

export function base64Encode(text: string, options: Base64EncodeOptions = {}): string {
  return base64EncodeBytes(utf8Encode(text), options)
}

/**
 * Decodes standard or URL-safe Base64. Tolerates whitespace and missing padding, and accepts
 * both alphabets (even mixed). Throws a Base64Error on characters outside them or on a
 * length that no Base64 string can have.
 */
export function base64DecodeBytes(input: string): Uint8Array {
  const clean = input.replace(/\s+/g, '')
  const body = clean.replace(/=+$/, '')
  const padding = clean.length - body.length
  if (padding > 2) throw new Base64Error('bad_length')
  for (let i = 0; i < body.length; i++) {
    if (LOOKUP[body[i]!] === undefined) throw new Base64Error('bad_char', i)
  }
  if (body.length % 4 === 1) throw new Base64Error('bad_length')

  const out = new Uint8Array(Math.floor((body.length * 3) / 4))
  let o = 0
  for (let i = 0; i < body.length; i += 4) {
    const c0 = LOOKUP[body[i]!]!
    const c1 = LOOKUP[body[i + 1]!]!
    const c2 = i + 2 < body.length ? LOOKUP[body[i + 2]!]! : 0
    const c3 = i + 3 < body.length ? LOOKUP[body[i + 3]!]! : 0
    const n = (c0 << 18) | (c1 << 12) | (c2 << 6) | c3
    out[o++] = (n >> 16) & 255
    if (i + 2 < body.length) out[o++] = (n >> 8) & 255
    if (i + 3 < body.length) out[o++] = n & 255
  }
  return out
}

export interface Base64DecodeResult {
  bytes: Uint8Array
  /** The decoded UTF-8 text, or null when the bytes are binary (not valid UTF-8). */
  text: string | null
}

export function base64Decode(input: string): Base64DecodeResult {
  const bytes = base64DecodeBytes(input)
  return { bytes, text: utf8Decode(bytes) }
}
