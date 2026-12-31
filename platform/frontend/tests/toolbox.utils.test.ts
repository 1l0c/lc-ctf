import { createHash, randomBytes } from 'node:crypto'
import { describe, expect, it } from 'vitest'
import {
  Base64Error,
  base64Decode,
  base64DecodeBytes,
  base64Encode,
  base64EncodeBytes,
} from '~/utils/toolbox/base64'
import { toHex, utf8Encode } from '~/utils/toolbox/bytes'
import { hashBytes, hashText, md5, sha1, sha256 } from '~/utils/toolbox/hash'
import { formatJson } from '~/utils/toolbox/json'
import { parseDate, parseTimestamp } from '~/utils/toolbox/timestamp'
import { UrlDecodeError, urlDecode, urlEncode } from '~/utils/toolbox/urlcodec'

const MILLION_A = 'a'.repeat(1_000_000)

describe('MD5 (RFC 1321 test suite)', () => {
  it.each([
    ['', 'd41d8cd98f00b204e9800998ecf8427e'],
    ['a', '0cc175b9c0f1b6a831c399e269772661'],
    ['abc', '900150983cd24fb0d6963f7d28e17f72'],
    ['message digest', 'f96b697d7cb7938d525a2f31aaf161d0'],
    ['abcdefghijklmnopqrstuvwxyz', 'c3fcd3d76192e4007dfb496cca67e13b'],
    [
      'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789',
      'd174ab98d277d9f5a5611c2c9f419d9f',
    ],
    ['1234567890'.repeat(8), '57edf4a22be3c955ac49da2e2107b67a'],
    ['The quick brown fox jumps over the lazy dog', '9e107d9d372bb6826bd81d3542a419d6'],
  ])('md5(%j)', (input, expected) => {
    expect(hashText('md5', input)).toBe(expected)
  })
})

describe('SHA-1 (FIPS 180 examples)', () => {
  it.each([
    ['', 'da39a3ee5e6b4b0d3255bfef95601890afd80709'],
    ['abc', 'a9993e364706816aba3e25717850c26c9cd0d89d'],
    [
      'abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq',
      '84983e441c3bd26ebaae4aa1f95129e5e54670f1',
    ],
    ['The quick brown fox jumps over the lazy dog', '2fd4e1c67a2d28fced849ee1bb76e7391b93eb12'],
  ])('sha1(%j)', (input, expected) => {
    expect(hashText('sha1', input)).toBe(expected)
  })

  it('hashes one million "a"', () => {
    expect(hashText('sha1', MILLION_A)).toBe('34aa973cd4c4daa4f61eeb2bdbad27316534016f')
  })
})

describe('SHA-256 (FIPS 180 examples)', () => {
  it.each([
    ['', 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'],
    ['abc', 'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad'],
    [
      'abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq',
      '248d6a61d20638b8e5c026930c3e6039a33ce45964ff2167f6ecedd419db06c1',
    ],
  ])('sha256(%j)', (input, expected) => {
    expect(hashText('sha256', input)).toBe(expected)
  })

  it('hashes one million "a"', () => {
    expect(hashText('sha256', MILLION_A)).toBe(
      'cdc76e5c9914fb9281a1c7e284d73e67f1809a48a497200e046d39ccc7112cd0',
    )
  })
})

describe('hashes against node:crypto', () => {
  it('match on UTF-8 text', () => {
    for (const text of [
      'héllo wörld',
      '✓ 日本語 🚩',
      'line\r\nbreak\t',
      'FLAG{0123456789abcdef}',
    ]) {
      for (const algo of ['md5', 'sha1', 'sha256'] as const) {
        expect(hashText(algo, text)).toBe(createHash(algo).update(text, 'utf8').digest('hex'))
      }
    }
  })

  it('match on every length around the 64-byte block boundaries', () => {
    for (let len = 0; len <= 200; len++) {
      const bytes = new Uint8Array(randomBytes(len))
      expect(toHex(md5(bytes))).toBe(createHash('md5').update(bytes).digest('hex'))
      expect(toHex(sha1(bytes))).toBe(createHash('sha1').update(bytes).digest('hex'))
      expect(toHex(sha256(bytes))).toBe(createHash('sha256').update(bytes).digest('hex'))
    }
    expect(hashBytes('md5', new Uint8Array([0xff, 0x00]))).toBe(
      createHash('md5')
        .update(Buffer.from([0xff, 0x00]))
        .digest('hex'),
    )
  })
})

describe('Base64', () => {
  it.each([
    ['', ''],
    ['f', 'Zg=='],
    ['fo', 'Zm8='],
    ['foo', 'Zm9v'],
    ['foob', 'Zm9vYg=='],
    ['fooba', 'Zm9vYmE='],
    ['foobar', 'Zm9vYmFy'],
  ])('RFC 4648 vector %j <-> %j', (text, encoded) => {
    expect(base64Encode(text)).toBe(encoded)
    expect(base64Decode(encoded).text).toBe(text)
  })

  it('is UTF-8 safe both ways', () => {
    expect(base64Encode('✓ à la mode')).toBe('4pyTIMOgIGxhIG1vZGU=')
    expect(base64Decode('4pyTIMOgIGxhIG1vZGU=').text).toBe('✓ à la mode')
    const emoji = '🚩 flag'
    expect(base64Decode(base64Encode(emoji)).text).toBe(emoji)
    expect(base64Encode(emoji)).toBe(Buffer.from(emoji, 'utf8').toString('base64'))
  })

  it('tolerates missing padding and whitespace', () => {
    expect(base64Decode('Zg').text).toBe('f')
    expect(base64Decode('Zm8').text).toBe('fo')
    expect(base64Decode('Zm9v\nYmFy ').text).toBe('foobar')
    expect(base64Decode('  Zm9vYg  ').text).toBe('foob')
  })

  it('accepts the URL-safe alphabet and encodes with it on request', () => {
    const bytes = new Uint8Array([0xfb, 0xff, 0xbf])
    expect(base64EncodeBytes(bytes)).toBe('+/+/')
    expect(base64EncodeBytes(bytes, { urlSafe: true })).toBe('-_-_')
    expect(Array.from(base64DecodeBytes('-_-_'))).toEqual([0xfb, 0xff, 0xbf])
    expect(Array.from(base64DecodeBytes('+/-_'))).toEqual([0xfb, 0xff, 0xbf])
    expect(base64Encode('f', { urlSafe: true })).toBe('Zg')
    // A JWT header segment.
    expect(base64Decode('eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9').text).toBe(
      '{"alg":"HS256","typ":"JWT"}',
    )
  })

  it('returns bytes and no text for binary data', () => {
    const result = base64Decode('/w==')
    expect(Array.from(result.bytes)).toEqual([0xff])
    expect(result.text).toBeNull()
  })

  it('round-trips random bytes like Buffer', () => {
    for (let len = 0; len < 40; len++) {
      const bytes = new Uint8Array(randomBytes(len))
      const encoded = base64EncodeBytes(bytes)
      expect(encoded).toBe(Buffer.from(bytes).toString('base64'))
      expect(Array.from(base64DecodeBytes(encoded))).toEqual(Array.from(bytes))
    }
  })

  it.each([
    ['Zm9v!', 'bad_char', 4],
    ['Zm9v YmFy*', 'bad_char', 8],
    ['Zg==Zg==', 'bad_char', 2],
    ['Z', 'bad_length', undefined],
    ['Zm9vY', 'bad_length', undefined],
    ['Zg===', 'bad_length', undefined],
  ])('rejects %j with %s', (input, code, position) => {
    let error: unknown
    try {
      base64DecodeBytes(input)
    } catch (err) {
      error = err
    }
    expect(error).toBeInstanceOf(Base64Error)
    expect((error as Base64Error).code).toBe(code)
    expect((error as Base64Error).position).toBe(position)
  })
})

describe('URL encoding', () => {
  it('encodes reserved characters and UTF-8', () => {
    expect(urlEncode("a b&c=d/e?f#g'")).toBe("a%20b%26c%3Dd%2Fe%3Ff%23g'")
    expect(urlEncode('é✓')).toBe('%C3%A9%E2%9C%93')
    expect(urlEncode('a b', { plusForSpace: true })).toBe('a+b')
  })

  it('decodes, with + as space only when asked', () => {
    expect(urlDecode('%3Cscript%3E%20x')).toBe('<script> x')
    expect(urlDecode('a+b')).toBe('a+b')
    expect(urlDecode('a+b%2B', { plusForSpace: true })).toBe('a b+')
    expect(urlDecode('%C3%A9')).toBe('é')
  })

  it.each(['%', '%E0%A4%A', '%zz', '%C3'])('rejects malformed escape %j', (input) => {
    expect(() => urlDecode(input)).toThrow(UrlDecodeError)
  })
})

describe('JSON formatter', () => {
  it('pretty-prints and minifies', () => {
    expect(formatJson('{"a":1,"b":[true,null]}')).toEqual({
      ok: true,
      output: '{\n  "a": 1,\n  "b": [\n    true,\n    null\n  ]\n}',
    })
    expect(formatJson('{ "a" : 1 }', 4)).toEqual({ ok: true, output: '{\n    "a": 1\n}' })
    expect(formatJson('{ "a" : [ 1, 2 ] }', 'minify')).toEqual({ ok: true, output: '{"a":[1,2]}' })
    expect(formatJson('   ')).toEqual({ ok: true, output: '' })
  })

  it('reports invalid input', () => {
    const result = formatJson("{'a': 1}")
    expect(result.ok).toBe(false)
    expect(!result.ok && result.message).toBeTruthy()
    expect(formatJson('{"a":1,}').ok).toBe(false)
  })
})

describe('Unix timestamps', () => {
  it('reads seconds and milliseconds', () => {
    const s = parseTimestamp('1700000000')!
    expect(s.iso).toBe('2023-11-14T22:13:20.000Z')
    expect(s.milliseconds).toBe(1_700_000_000_000)
    expect(s.fromMilliseconds).toBe(false)
    const ms = parseTimestamp('1700000000123')!
    expect(ms.iso).toBe('2023-11-14T22:13:20.123Z')
    expect(ms.seconds).toBe(1_700_000_000)
    expect(ms.fromMilliseconds).toBe(true)
    expect(parseTimestamp('0')!.iso).toBe('1970-01-01T00:00:00.000Z')
    expect(parseTimestamp('-86400')!.iso).toBe('1969-12-31T00:00:00.000Z')
    expect(parseTimestamp('1.5')!.milliseconds).toBe(1500)
  })

  it('reads dates', () => {
    expect(parseDate('2026-11-12T09:30:00Z')!.seconds).toBe(1_794_475_800)
    expect(parseDate('2026-11-12T09:30:00+01:00')!.iso).toBe('2026-11-12T08:30:00.000Z')
  })

  it('rejects junk and out-of-range values', () => {
    expect(parseTimestamp('12abc')).toBeNull()
    expect(parseTimestamp('')).toBeNull()
    expect(parseTimestamp('99999999999999999999')).toBeNull()
    expect(parseDate('not a date')).toBeNull()
    expect(parseDate('')).toBeNull()
  })

  it('encodes text before hashing (sanity check of utf8Encode)', () => {
    expect(Array.from(utf8Encode('é'))).toEqual([0xc3, 0xa9])
  })
})
