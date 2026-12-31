// django.core.signing.dumps() and loads() in plain TypeScript, byte for byte as Django 6.0.6 does
// them with the defaults: JSONSerializer (json.dumps with separators=(",", ":") and ensure_ascii),
// no compression, TimestampSigner with HMAC-SHA256, the key derived as salted_hmac() does it,
// a base62 timestamp and URL-safe Base64 without padding. Tested against vectors generated with
// the real Django (tests/fixtures/django_signing_vectors.py).
//
// The JSON payload is parsed and re-serialised the way Python's json module does it, not with
// JSON.parse/JSON.stringify: Python keeps key order (JS moves integer-like keys first), keeps
// integers exact, prints floats with repr() ("1.0", "1e+16") and escapes non-ASCII as \uXXXX.
import { base64DecodeBytes, base64EncodeBytes } from './base64'
import { utf8Encode } from './bytes'
import { sha256 } from './hash'

export const DEFAULT_SALT = 'django.core.signing'
/** Signer uses this salt when the given one is empty ("salt or module.ClassName"). */
export const EMPTY_SALT_FALLBACK = 'django.core.signing.TimestampSigner'
const SEP = ':'
const BASE62 = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz'

// ---------- HMAC-SHA256 (RFC 2104) ----------

function concat(...parts: Uint8Array[]): Uint8Array {
  const out = new Uint8Array(parts.reduce((n, p) => n + p.length, 0))
  let offset = 0
  for (const part of parts) {
    out.set(part, offset)
    offset += part.length
  }
  return out
}

export function hmacSha256(key: Uint8Array, message: Uint8Array): Uint8Array {
  const block = 64
  const k = new Uint8Array(block)
  k.set(key.length > block ? sha256(key) : key)
  const inner = k.map((b) => b ^ 0x36)
  const outer = k.map((b) => b ^ 0x5c)
  return sha256(concat(outer, sha256(concat(inner, message))))
}

/** django.utils.crypto.salted_hmac(key_salt, value, secret, algorithm="sha256"). */
export function saltedHmacSha256(keySalt: string, value: string, secret: string): Uint8Array {
  const derived = sha256(concat(utf8Encode(keySalt), utf8Encode(secret)))
  return hmacSha256(derived, utf8Encode(value))
}

// ---------- base62 and base64 ----------

export function b62Encode(n: number): string {
  if (!Number.isSafeInteger(n)) throw new RangeError('timestamp must be an integer')
  if (n === 0) return '0'
  const sign = n < 0 ? '-' : ''
  let rest = Math.abs(n)
  let out = ''
  while (rest > 0) {
    out = BASE62[rest % 62]! + out
    rest = Math.floor(rest / 62)
  }
  return sign + out
}

/** Returns null for text Django's b62_decode would reject. */
export function b62Decode(text: string): number | null {
  if (text === '0') return 0
  let sign = 1
  let digits = text
  if (digits.startsWith('-')) {
    sign = -1
    digits = digits.slice(1)
  }
  if (!digits) return null
  let n = 0
  for (const ch of digits) {
    const d = BASE62.indexOf(ch)
    if (d < 0) return null
    n = n * 62 + d
  }
  return Number.isSafeInteger(n) ? sign * n : null
}

const b64 = (bytes: Uint8Array) => base64EncodeBytes(bytes, { urlSafe: true })

// ---------- Python-compatible JSON ----------

export class PythonJsonError extends Error {
  constructor(
    message: string,
    public readonly position: number,
  ) {
    super(message)
    this.name = 'PythonJsonError'
  }
}

/** Python's float.__repr__ (what json.dumps prints), including NaN and the infinities. */
export function pythonFloatRepr(x: number): string {
  if (Number.isNaN(x)) return 'NaN'
  if (x === Infinity) return 'Infinity'
  if (x === -Infinity) return '-Infinity'
  if (x === 0) return Object.is(x, -0) ? '-0.0' : '0.0'
  const sign = x < 0 ? '-' : ''
  // toExponential() without an argument gives the shortest round-trip digits, as repr() does.
  const [mantissa, exponent] = Math.abs(x).toExponential().split('e') as [string, string]
  const digits = mantissa.replace('.', '')
  const decpt = Number(exponent) + 1
  if (decpt <= -4 || decpt > 16) {
    const exp = decpt - 1
    const body = digits.length > 1 ? `${digits[0]}.${digits.slice(1)}` : digits
    const expText = String(Math.abs(exp)).padStart(2, '0')
    return `${sign}${body}e${exp < 0 ? '-' : '+'}${expText}`
  }
  if (decpt <= 0) return `${sign}0.${'0'.repeat(-decpt)}${digits}`
  if (decpt >= digits.length) return `${sign}${digits}${'0'.repeat(decpt - digits.length)}.0`
  return `${sign}${digits.slice(0, decpt)}.${digits.slice(decpt)}`
}

const ESCAPES: Record<string, string> = {
  '"': '\\"',
  '\\': '\\\\',
  '\n': '\\n',
  '\r': '\\r',
  '\t': '\\t',
  '\b': '\\b',
  '\f': '\\f',
}

/** json.dumps(str) with ensure_ascii=True: everything outside ' '..'~' becomes \uXXXX. */
export function pythonJsonString(text: string): string {
  let out = '"'
  for (let i = 0; i < text.length; i++) {
    const ch = text[i]!
    const code = text.charCodeAt(i)
    if (ESCAPES[ch]) out += ESCAPES[ch]
    else if (code >= 0x20 && code <= 0x7e) out += ch
    else out += `\\u${code.toString(16).padStart(4, '0')}`
  }
  return out + '"'
}

/**
 * Parses JSON as Python's json.loads() does (NaN, Infinity and -Infinity allowed, raw control
 * characters in strings rejected, duplicate keys keep their first position and last value) and
 * returns json.dumps(value, separators=(",", ":")). Throws PythonJsonError.
 */
export function pythonCompactJson(text: string): string {
  let i = 0
  const fail = (message: string): never => {
    throw new PythonJsonError(message, i)
  }
  const ws = () => {
    while (i < text.length && ' \t\n\r'.includes(text[i]!)) i++
  }
  const literal = (word: string, out: string): string | null => {
    if (!text.startsWith(word, i)) return null
    i += word.length
    return out
  }

  function parseString(): string {
    i++ // opening quote
    let out = ''
    for (;;) {
      if (i >= text.length) fail('Unterminated string')
      const ch = text[i]!
      const code = text.charCodeAt(i)
      if (ch === '"') {
        i++
        return out
      }
      if (code < 0x20) fail('Invalid control character in string')
      if (ch !== '\\') {
        out += ch
        i++
        continue
      }
      const esc = text[i + 1]
      const simple: Record<string, string> = {
        '"': '"',
        '\\': '\\',
        '/': '/',
        b: '\b',
        f: '\f',
        n: '\n',
        r: '\r',
        t: '\t',
      }
      if (esc !== undefined && esc in simple) {
        out += simple[esc]
        i += 2
      } else if (esc === 'u') {
        const hex = text.slice(i + 2, i + 6)
        if (!/^[0-9a-fA-F]{4}$/.test(hex)) fail('Invalid \\uXXXX escape')
        out += String.fromCharCode(parseInt(hex, 16))
        i += 6
      } else {
        fail('Invalid \\escape')
      }
    }
  }

  function parseNumber(): string {
    const match = /^(-?(?:0|[1-9][0-9]*))(\.[0-9]+)?([eE][-+]?[0-9]+)?/.exec(text.slice(i))
    if (!match) return fail('Expecting value')
    i += match[0].length
    if (match[2] || match[3]) return pythonFloatRepr(Number(match[0]))
    return BigInt(match[1]!).toString()
  }

  function parseValue(): string {
    ws()
    const ch = text[i]
    if (ch === '"') return pythonJsonString(parseString())
    if (ch === '{') return parseObject()
    if (ch === '[') return parseArray()
    const word =
      literal('null', 'null') ??
      literal('true', 'true') ??
      literal('false', 'false') ??
      literal('NaN', 'NaN') ??
      literal('Infinity', 'Infinity') ??
      literal('-Infinity', '-Infinity')
    if (word !== null) return word
    if (ch === '-' || (ch !== undefined && ch >= '0' && ch <= '9')) return parseNumber()
    return fail('Expecting value')
  }

  function parseObject(): string {
    i++
    const entries = new Map<string, string>()
    ws()
    if (text[i] === '}') {
      i++
      return '{}'
    }
    for (;;) {
      ws()
      if (text[i] !== '"') fail('Expecting property name enclosed in double quotes')
      const key = parseString()
      ws()
      if (text[i] !== ':') fail("Expecting ':' delimiter")
      i++
      entries.set(key, parseValue())
      ws()
      if (text[i] === '}') {
        i++
        break
      }
      if (text[i] !== ',') fail("Expecting ',' delimiter")
      i++
    }
    return `{${[...entries].map(([k, v]) => `${pythonJsonString(k)}:${v}`).join(',')}}`
  }

  function parseArray(): string {
    i++
    const items: string[] = []
    ws()
    if (text[i] === ']') {
      i++
      return '[]'
    }
    for (;;) {
      items.push(parseValue())
      ws()
      if (text[i] === ']') {
        i++
        break
      }
      if (text[i] !== ',') fail("Expecting ',' delimiter")
      i++
    }
    return `[${items.join(',')}]`
  }

  const out = parseValue()
  ws()
  if (i < text.length) fail('Extra data')
  return out
}

// ---------- dumps / loads ----------

function effectiveSalt(salt: string): string {
  return salt || EMPTY_SALT_FALLBACK
}

/** Signer.signature(): base64 of salted_hmac(salt + "signer", value, key, "sha256"). */
export function djangoSignature(value: string, key: string, salt: string): string {
  return b64(saltedHmacSha256(`${effectiveSalt(salt)}signer`, value, key))
}

export interface DumpsInput {
  /** The payload as JSON text. */
  json: string
  key: string
  salt?: string
  /** Unix seconds; Django uses int(time.time()). */
  timestamp: number
}

export interface DumpsResult {
  token: string
  /** What JSONSerializer produced (compact JSON, ASCII only). */
  serialized: string
}

/** signing.dumps(obj, key=key, salt=salt). Throws PythonJsonError on invalid JSON. */
export function djangoDumps({
  json,
  key,
  salt = DEFAULT_SALT,
  timestamp,
}: DumpsInput): DumpsResult {
  if (!key) throw new Error('key is required')
  const serialized = pythonCompactJson(json)
  // ensure_ascii makes the serialised text pure ASCII, so its latin-1 bytes are its UTF-8 bytes.
  const value = `${b64(utf8Encode(serialized))}${SEP}${b62Encode(Math.trunc(timestamp))}`
  return { token: `${value}${SEP}${djangoSignature(value, key, salt)}`, serialized }
}

export type LoadsError = 'no_separator' | 'no_timestamp' | 'bad_timestamp' | 'bad_base64'

export interface LoadsResult {
  /** True when the signature matches this key and salt (what loads() checks first). */
  valid: boolean
  /** The structure could not be read; the other fields are null. */
  error: LoadsError | null
  /** The serialised payload as Django reads it (latin-1); null if compressed and not inflatable. */
  payload: string | null
  /** Unix seconds from the base62 timestamp. */
  timestamp: number | null
  compressed: boolean
  signature: string | null
  expectedSignature: string | null
}

/** Inflates zlib data (signing.dumps(compress=True)); null when the runtime cannot or it fails. */
async function inflateZlib(bytes: Uint8Array): Promise<Uint8Array | null> {
  if (typeof DecompressionStream === 'undefined') return null
  try {
    const stream = new Blob([bytes as BlobPart])
      .stream()
      .pipeThrough(new DecompressionStream('deflate'))
    return new Uint8Array(await new Response(stream).arrayBuffer())
  } catch {
    return null
  }
}

function latin1(bytes: Uint8Array): string {
  let out = ''
  for (const b of bytes) out += String.fromCharCode(b)
  return out
}

/**
 * Reads a signing.dumps() token: checks the signature for this key and salt (as loads() does)
 * and decodes the payload and timestamp whether or not the signature is valid.
 */
export async function djangoLoads(
  token: string,
  key: string,
  salt: string = DEFAULT_SALT,
): Promise<LoadsResult> {
  const empty = {
    valid: false,
    payload: null,
    timestamp: null,
    compressed: false,
    signature: null,
    expectedSignature: null,
  }
  const trimmed = token.trim()
  const cut = trimmed.lastIndexOf(SEP)
  if (cut < 0) return { ...empty, error: 'no_separator' }
  const value = trimmed.slice(0, cut)
  const signature = trimmed.slice(cut + 1)
  const expectedSignature = key ? djangoSignature(value, key, salt) : null
  const valid = expectedSignature !== null && expectedSignature === signature
  const tsCut = value.lastIndexOf(SEP)
  if (tsCut < 0) return { ...empty, error: 'no_timestamp', signature, expectedSignature, valid }
  const timestamp = b62Decode(value.slice(tsCut + 1))
  const signed = { signature, expectedSignature, valid }
  if (timestamp === null) return { ...empty, ...signed, error: 'bad_timestamp' }
  let base64d = value.slice(0, tsCut)
  const compressed = base64d.startsWith('.')
  if (compressed) base64d = base64d.slice(1)
  let data: Uint8Array | null
  try {
    data = base64DecodeBytes(base64d)
  } catch {
    return { ...empty, ...signed, timestamp, compressed, error: 'bad_base64' }
  }
  if (compressed) data = await inflateZlib(data)
  return {
    ...signed,
    error: null,
    timestamp,
    compressed,
    payload: data ? latin1(data) : null,
  }
}
