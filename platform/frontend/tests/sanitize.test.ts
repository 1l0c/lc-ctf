// @vitest-environment jsdom
// DOMPurify needs a faithful DOM: happy-dom mangles its output, so these run in jsdom.
import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import MarkdownView from '~/components/common/MarkdownView.vue'
import CodeView from '~/components/common/CodeView.vue'
import { renderMarkdown } from '~/utils/markdown'
import { highlightCode } from '~/utils/highlight'
import { sanitizeMarkdownHtml } from '~/utils/sanitize'

const hasHandler = (root: Element) =>
  [root, ...root.querySelectorAll('*')].some((el) =>
    [...el.attributes].some((a) => a.name.startsWith('on')),
  )

describe('renderMarkdown', () => {
  it('renders markdown', () => {
    const html = renderMarkdown('**bold** and `code`\n\n- item')
    expect(html).toContain('<strong>bold</strong>')
    expect(html).toContain('<code>code</code>')
    expect(html).toContain('<li>item</li>')
  })

  it('escapes raw HTML instead of rendering it', () => {
    const html = renderMarkdown('<script>alert(1)</script> <img src=x onerror=alert(1)>')
    expect(html).not.toContain('<script')
    expect(html).not.toContain('<img')
    expect(html).toContain('&lt;img src=x onerror=alert(1)&gt;')
  })

  it('drops javascript: links and opens others in a new tab', () => {
    const html = renderMarkdown('[x](javascript:alert(1)) [ok](https://example.com)')
    expect(html).not.toContain('href="javascript:')
    expect(html.match(/<a /g)).toHaveLength(1)
    expect(html).toContain('href="https://example.com"')
    expect(html).toContain('target="_blank"')
    expect(html).toContain('rel="noopener noreferrer nofollow"')
  })

  it('handles empty input', () => {
    expect(renderMarkdown(null)).toBe('')
  })
})

describe('sanitizeMarkdownHtml', () => {
  it('removes handlers, styles, forms and images even if markdown let them through', () => {
    const div = document.createElement('div')
    div.innerHTML = sanitizeMarkdownHtml(
      '<p style="x" onclick="y">a</p><img src=x onerror=1><form><input></form><svg><script>1</script></svg><a href="data:text/html,x">d</a>',
    )
    expect(hasHandler(div)).toBe(false)
    expect(div.querySelector('img, form, input, svg, script, [style]')).toBeNull()
    expect(div.querySelector('a')?.getAttribute('href')).toBeNull()
  })
})

describe('MarkdownView', () => {
  it('joins hard-wrapped lab.toml lines into one paragraph and renders inline code', () => {
    const wrapper = mount(MarkdownView, {
      props: { source: 'Compute the total from\n`product.price`. <img src=x onerror=alert(1)>' },
    })
    expect(wrapper.findAll('p')).toHaveLength(1)
    expect(wrapper.get('code').text()).toBe('product.price')
    expect(wrapper.find('img').exists()).toBe(false)
  })

  it('mounts and renders sanitised markdown', () => {
    const wrapper = mount(MarkdownView, {
      props: { source: '**bold** <img src=x onerror=alert(1)>\n\n[ok](https://example.com)' },
    })
    expect(wrapper.find('strong').text()).toBe('bold')
    expect(wrapper.find('img').exists()).toBe(false)
    expect(wrapper.text()).toContain('<img src=x onerror=alert(1)>')
    expect(hasHandler(wrapper.element as Element)).toBe(false)
    expect(wrapper.get('a').attributes('target')).toBe('_blank')
  })
})

describe('highlightCode and CodeView', () => {
  it('produces only token spans and escapes the source', () => {
    const html = highlightCode('x = "<script>alert(1)</script>"', 'python')
    const div = document.createElement('div')
    div.innerHTML = html
    expect(div.querySelector('script')).toBeNull()
    expect([...div.querySelectorAll('*')].every((el) => el.tagName === 'SPAN')).toBe(true)
    expect(div.textContent).toBe('x = "<script>alert(1)</script>"')
  })

  it('maps aliases and falls back to plain text', () => {
    expect(highlightCode('<b>x</b>', 'html')).toContain('token')
    const plain = highlightCode('<b>x</b>', 'cobol')
    expect(plain).toBe('&lt;b&gt;x&lt;/b&gt;')
  })

  it('renders line numbers and highlighted code', () => {
    const code = 'def view(request):\n    return "<script>alert(1)</script>"\n'
    const wrapper = mount(CodeView, { props: { code, language: 'python' } })
    expect(wrapper.findAll('.code-view__gutter span')).toHaveLength(2)
    expect(wrapper.findAll('.token.keyword').map((t) => t.text())).toContain('return')
    expect(wrapper.find('script').exists()).toBe(false)
    expect(wrapper.text()).toContain('<script>alert(1)</script>')
  })
})
