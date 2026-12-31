import { createHmac } from 'node:crypto'
import { describe, expect, it } from 'vitest'
import { toHex, utf8Encode } from '~/utils/toolbox/bytes'
import {
  b62Decode,
  b62Encode,
  djangoDumps,
  djangoLoads,
  hmacSha256,
  PythonJsonError,
  pythonCompactJson,
  pythonFloatRepr,
} from '~/utils/toolbox/djangoSigner'
import vectors from './fixtures/django-signing-vectors.json'

// Vectors come from the real django.core.signing (see tests/fixtures/django_signing_vectors.py).
describe('Django signer vectors', () => {
  it('were generated with Django 6.0.6', () => {
    expect(vectors.django).toBe('6.0.6')
    expect(vectors.dumps.length).toBeGreaterThanOrEqual(15)
  })

  it.each(vectors.dumps.map((v) => [v.name, v] as const))('dumps: %s', (_, v) => {
    const result = djangoDumps({ json: v.json, key: v.key, salt: v.salt, timestamp: v.time })
    expect(result.serialized).toBe(v.serialized)
    expect(result.token).toBe(v.token)
  })

  it.each(vectors.dumps.map((v) => [v.name, v] as const))('loads round trip: %s', async (_, v) => {
    const result = await djangoLoads(v.token, v.key, v.salt)
    expect(result).toMatchObject({ valid: true, error: null, timestamp: v.timestamp })
    expect(result.payload).toBe(v.serialized)
  })

  it.each(vectors.loads.map((v) => [v.name, v] as const))('loads: %s', async (_, v) => {
    const result = await djangoLoads(v.token, v.key, v.salt)
    expect(result.valid).toBe(v.valid)
    if (v.valid) expect(pythonCompactJson(result.payload!)).toBe(v.payload)
  })

  it('covers a non-default salt and a non-ASCII key', () => {
    expect(vectors.dumps.some((v) => v.salt !== 'django.core.signing' && v.salt !== '')).toBe(true)
    expect(vectors.dumps.some((v) => /[^\x20-\x7e]/.test(v.key))).toBe(true)
  })
})

describe('djangoLoads', () => {
  const valid = vectors.loads.find((v) => v.name === 'valid')!

  it('decodes payload and timestamp even when the signature is wrong', async () => {
    const result = await djangoLoads(valid.token, 'wrong', valid.salt)
    expect(result.valid).toBe(false)
    expect(result.payload).toBe('{"user":42,"admin":false}')
    expect(result.timestamp).toBe(1772442840)
    expect(result.signature).not.toBe(result.expectedSignature)
  })

  it('inflates compressed tokens', async () => {
    const compressed = vectors.loads.find((v) => v.name === 'compressed')!
    const result = await djangoLoads(compressed.token, compressed.key, compressed.salt)
    expect(result.compressed).toBe(true)
    expect(result.valid).toBe(true)
    expect(JSON.parse(result.payload!)).toEqual({ items: Array(40).fill('abc') })
  })

  it('reports malformed tokens', async () => {
    expect((await djangoLoads('nocolon', 'k')).error).toBe('no_separator')
    expect((await djangoLoads('abc:sig', 'k')).error).toBe('no_timestamp')
    expect((await djangoLoads('abc:!!:sig', 'k')).error).toBe('bad_timestamp')
    expect((await djangoLoads('a$c:1:sig', 'k')).error).toBe('bad_base64')
  })

  it('never calls a signature valid without a key', async () => {
    const result = await djangoLoads(valid.token, '', valid.salt)
    expect(result.valid).toBe(false)
    expect(result.expectedSignature).toBeNull()
  })
})

describe('building blocks', () => {
  it('HMAC-SHA256 matches node:crypto, also for long keys', () => {
    for (const key of ['', 'key', 'k'.repeat(64), 'k'.repeat(200), 'clé 🔑']) {
      const msg = 'The quick brown fox jumps over the lazy dog'
      expect(toHex(hmacSha256(utf8Encode(key), utf8Encode(msg)))).toBe(
        createHmac('sha256', key).update(msg).digest('hex'),
      )
    }
  })

  it('base62 round trips like Django', () => {
    expect(b62Encode(0)).toBe('0')
    expect(b62Encode(61)).toBe('z')
    expect(b62Encode(62)).toBe('10')
    expect(b62Encode(-62)).toBe('-10')
    expect(b62Encode(1772442840)).toBe('1vwzLk')
    expect(b62Decode('1vwzLk')).toBe(1772442840)
    expect(b62Decode('-10')).toBe(-62)
    expect(b62Decode('')).toBeNull()
    expect(b62Decode('a+b')).toBeNull()
  })

  it('prints floats as Python repr()', () => {
    expect(pythonFloatRepr(1)).toBe('1.0')
    expect(pythonFloatRepr(-0)).toBe('-0.0')
    expect(pythonFloatRepr(1e16)).toBe('1e+16')
    expect(pythonFloatRepr(1e-5)).toBe('1e-05')
    expect(pythonFloatRepr(0.0001)).toBe('0.0001')
    expect(pythonFloatRepr(123.456)).toBe('123.456')
    expect(pythonFloatRepr(NaN)).toBe('NaN')
  })

  it('rejects what json.loads rejects', () => {
    for (const bad of ['', '{', '[1,]', "{'a': 1}", '01', '"tab\there"', '{"a" 1}', 'nul', '1 2']) {
      expect(() => pythonCompactJson(bad), bad).toThrow(PythonJsonError)
    }
  })

  it('requires a key to sign', () => {
    expect(() => djangoDumps({ json: '{}', key: '', timestamp: 0 })).toThrow()
  })
})
