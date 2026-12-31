import { afterEach, describe, expect, it, vi } from 'vitest'
import Base64Tool from '~/components/toolbox/Base64Tool.vue'
import DjangoSignerTool from '~/components/toolbox/DjangoSignerTool.vue'
import HashTool from '~/components/toolbox/HashTool.vue'
import JsonTool from '~/components/toolbox/JsonTool.vue'
import TimestampTool from '~/components/toolbox/TimestampTool.vue'
import ToolboxGrid from '~/components/toolbox/ToolboxGrid.vue'
import UrlTool from '~/components/toolbox/UrlTool.vue'
import { TOOLS } from '~/utils/toolbox/registry'
import { flush, mountWith } from './helpers'
import vectors from './fixtures/django-signing-vectors.json'

afterEach(() => {
  document.body.innerHTML = ''
  vi.restoreAllMocks()
})

async function type(wrapper: ReturnType<typeof mountWith>, text: string) {
  const field = wrapper.find('[data-test="tool-input"] textarea').exists()
    ? wrapper.get('[data-test="tool-input"] textarea')
    : wrapper.get('[data-test="tool-input"] input')
  await field.setValue(text)
}

const output = (wrapper: ReturnType<typeof mountWith>) =>
  wrapper.get('[data-test="tool-output-value"]').text()

describe('Toolbox page', () => {
  it('links to one page per registered tool and sends nothing to the server', () => {
    const post = vi.spyOn(globalThis, 'fetch')
    const wrapper = mountWith(ToolboxGrid)
    const links = wrapper.findAll('[data-test="tool-link"]')
    expect(links.map((c) => c.attributes('data-tool'))).toEqual(TOOLS.map((t) => t.key))
    expect(links.map((c) => c.attributes('href'))).toEqual(TOOLS.map((t) => `/toolbox/${t.key}`))
    expect(wrapper.text()).toContain('Base64')
    expect(wrapper.text()).toContain('Unix timestamp')
    expect(post).not.toHaveBeenCalled()
  })
})

describe('Base64Tool', () => {
  it('encodes UTF-8 text, optionally URL-safe', async () => {
    const wrapper = mountWith(Base64Tool)
    await type(wrapper, 'é?>')
    expect(output(wrapper)).toBe('w6k/Pg==')
    await wrapper.get('[data-test="url-safe"] input').setValue(true)
    expect(output(wrapper)).toBe('w6k_Pg')
  })

  it('decodes tolerant input and shows binary as hex', async () => {
    const wrapper = mountWith(Base64Tool)
    await wrapper.get('[data-test="mode-decode"]').trigger('click')
    await type(wrapper, 'w6k_Pg')
    expect(output(wrapper)).toBe('é?>')
    await type(wrapper, '/w==')
    expect(output(wrapper)).toBe('ff')
    expect(wrapper.get('[data-test="tool-output-note"]').text()).toContain('1 bytes as hex')
  })

  it('explains invalid input and renders hostile output as text', async () => {
    const wrapper = mountWith(Base64Tool)
    await wrapper.get('[data-test="mode-decode"]').trigger('click')
    await type(wrapper, 'Zm9v!')
    expect(wrapper.get('[data-test="tool-error"]').text()).toContain('position 5')
    await type(wrapper, 'Z')
    expect(wrapper.get('[data-test="tool-error"]').text()).toContain('length')
    // "<img src=x onerror=alert(1)>" in Base64.
    await type(wrapper, 'PGltZyBzcmM9eCBvbmVycm9yPWFsZXJ0KDEpPg==')
    expect(output(wrapper)).toBe('<img src=x onerror=alert(1)>')
    expect(wrapper.find('img').exists()).toBe(false)
  })
})

describe('UrlTool', () => {
  it('encodes and decodes, with + for spaces on request', async () => {
    const wrapper = mountWith(UrlTool)
    await type(wrapper, 'a b&c')
    expect(output(wrapper)).toBe('a%20b%26c')
    await wrapper.get('[data-test="plus-space"] input').setValue(true)
    expect(output(wrapper)).toBe('a+b%26c')
    await wrapper.get('[data-test="mode-decode"]').trigger('click')
    await type(wrapper, 'x+y%3D1')
    expect(output(wrapper)).toBe('x y=1')
  })

  it('reports a malformed escape', async () => {
    const wrapper = mountWith(UrlTool)
    await wrapper.get('[data-test="mode-decode"]').trigger('click')
    await type(wrapper, '%E0%A4%A')
    expect(wrapper.get('[data-test="tool-error"]').text()).toContain('malformed')
  })
})

describe('HashTool', () => {
  it('shows MD5, SHA-1 and SHA-256 of the text', async () => {
    const wrapper = mountWith(HashTool)
    await type(wrapper, 'abc')
    const values = wrapper.findAll('[data-test="tool-output-value"]').map((v) => v.text())
    expect(values).toEqual([
      '900150983cd24fb0d6963f7d28e17f72',
      'a9993e364706816aba3e25717850c26c9cd0d89d',
      'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad',
    ])
    expect(wrapper.text()).toContain('SHA-256')
  })
})

describe('JsonTool', () => {
  it('formats, minifies and reports errors', async () => {
    const wrapper = mountWith(JsonTool)
    await type(wrapper, '{"a":[1,2]}')
    expect(output(wrapper)).toBe('{\n  "a": [\n    1,\n    2\n  ]\n}')
    await wrapper.get('[data-test="minify"]').trigger('click')
    expect(output(wrapper)).toBe('{"a":[1,2]}')
    await type(wrapper, '{"a":')
    expect(wrapper.get('[data-test="tool-error"]').text()).toContain('Not valid JSON')
  })
})

describe('TimestampTool', () => {
  it('converts seconds, milliseconds and dates', async () => {
    const wrapper = mountWith(TimestampTool)
    await type(wrapper, '1700000000')
    const field = (name: string) =>
      wrapper.get(`[data-field="${name}"] [data-test="tool-output-value"]`).text()
    expect(field('utc')).toBe('2023-11-14T22:13:20.000Z')
    expect(field('milliseconds')).toBe('1700000000000')
    await type(wrapper, '1700000000123')
    expect(field('seconds')).toBe('1700000000')
    expect(wrapper.text()).toContain('Read as milliseconds')
    await type(wrapper, '2026-11-12T09:30:00Z')
    expect(field('seconds')).toBe('1794475800')
  })

  it('fills the current time and rejects junk', async () => {
    vi.spyOn(Date, 'now').mockReturnValue(1_794_475_800_000)
    const wrapper = mountWith(TimestampTool)
    await wrapper.get('[data-test="now"]').trigger('click')
    expect((wrapper.get('[data-test="tool-input"] input').element as HTMLInputElement).value).toBe(
      '1794475800',
    )
    await type(wrapper, 'yesterday-ish')
    expect(wrapper.find('[data-test="tool-error"]').exists()).toBe(true)
  })
})

describe('DjangoSignerTool', () => {
  const field = (wrapper: ReturnType<typeof mountWith>, name: string) =>
    wrapper.find(`[data-test="${name}"] textarea`).exists()
      ? wrapper.get(`[data-test="${name}"] textarea`)
      : wrapper.get(`[data-test="${name}"] input`)
  const outputOf = (wrapper: ReturnType<typeof mountWith>, name: string) =>
    wrapper.get(`[data-field="${name}"] [data-test="tool-output-value"]`).text()

  it('signs exactly like Django with the default and a custom salt', async () => {
    const wrapper = mountWith(DjangoSignerTool)
    expect((field(wrapper, 'signer-salt').element as HTMLInputElement).value).toBe(
      'django.core.signing',
    )
    for (const name of ['non-default salt', 'non-ASCII key']) {
      const v = vectors.dumps.find((d) => d.name === name)!
      await field(wrapper, 'signer-key').setValue(v.key)
      await field(wrapper, 'signer-salt').setValue(v.salt)
      await field(wrapper, 'signer-timestamp').setValue(String(v.timestamp))
      await field(wrapper, 'signer-payload').setValue(v.json)
      expect(outputOf(wrapper, 'token')).toBe(v.token)
      expect(outputOf(wrapper, 'serialized')).toBe(v.serialized)
    }
  })

  it('asks for a key and explains invalid JSON', async () => {
    const wrapper = mountWith(DjangoSignerTool)
    await field(wrapper, 'signer-payload').setValue('{"a": 1}')
    expect(wrapper.get('[data-test="tool-error"]').text()).toContain('key')
    await field(wrapper, 'signer-key').setValue('k')
    await field(wrapper, 'signer-payload').setValue("{'a': 1}")
    expect(wrapper.get('[data-test="tool-error"]').text()).toContain('Not valid JSON')
  })

  it('verifies a token, and still decodes it with the wrong key', async () => {
    const v = vectors.loads.find((d) => d.name === 'valid')!
    const wrapper = mountWith(DjangoSignerTool)
    await wrapper.get('[data-test="mode-verify"]').trigger('click')
    await field(wrapper, 'signer-key').setValue(v.key)
    await field(wrapper, 'signer-salt').setValue(v.salt)
    await field(wrapper, 'signer-token').setValue(v.token)
    await flush()
    expect(wrapper.get('[data-valid]').attributes('data-valid')).toBe('true')
    expect(outputOf(wrapper, 'payload')).toBe('{"user":42,"admin":false}')
    expect(outputOf(wrapper, 'timestamp')).toBe('1772442840')
    expect(wrapper.get('[data-field="timestamp"] [data-test="tool-output-note"]').text()).toBe(
      '2026-03-02T09:14:00Z',
    )
    await field(wrapper, 'signer-key').setValue('wrong')
    await flush()
    expect(wrapper.get('[data-valid]').attributes('data-valid')).toBe('false')
    expect(outputOf(wrapper, 'payload')).toBe('{"user":42,"admin":false}')
    await field(wrapper, 'signer-token').setValue('not a token')
    await flush()
    expect(wrapper.get('[data-test="tool-error"]').text()).toContain('no colon')
  })

  it('renders a hostile payload as text', async () => {
    const wrapper = mountWith(DjangoSignerTool)
    await wrapper.get('[data-test="mode-verify"]').trigger('click')
    // base64url of <img src=x onerror=alert(1)>, a timestamp and a junk signature.
    await field(wrapper, 'signer-token').setValue('PGltZyBzcmM9eCBvbmVycm9yPWFsZXJ0KDEpPg:1:x')
    await flush()
    expect(outputOf(wrapper, 'payload')).toBe('<img src=x onerror=alert(1)>')
    expect(wrapper.find('img').exists()).toBe(false)
  })
})
