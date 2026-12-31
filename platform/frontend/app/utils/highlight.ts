import Prism from 'prismjs'
import 'prismjs/components/prism-markup-templating'
import 'prismjs/components/prism-python'
import 'prismjs/components/prism-django'
import 'prismjs/components/prism-typescript'
import 'prismjs/components/prism-json'
import 'prismjs/components/prism-bash'
import 'prismjs/components/prism-sql'
import 'prismjs/components/prism-toml'
import 'prismjs/components/prism-yaml'
import 'prismjs/components/prism-docker'
import 'prismjs/components/prism-diff'
import { sanitizeHighlightHtml } from './sanitize'

const ALIASES: Record<string, string> = {
  py: 'python',
  html: 'markup',
  xml: 'markup',
  vue: 'markup',
  js: 'javascript',
  ts: 'typescript',
  sh: 'bash',
  shell: 'bash',
  jinja2: 'django',
  dockerfile: 'docker',
  yml: 'yaml',
}

export function resolveLanguage(language: string | null | undefined): string | null {
  if (!language) return null
  const id = language.toLowerCase()
  const resolved = ALIASES[id] ?? id
  return Prism.languages[resolved] ? resolved : null
}

function escapeHtml(text: string): string {
  return text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
}

/**
 * Returns highlighted HTML for the code. Prism escapes the code text itself; the result is
 * sanitised again so only `<span class>` elements can reach the DOM.
 */
export function highlightCode(code: string, language: string | null | undefined): string {
  const lang = resolveLanguage(language)
  const html = lang ? Prism.highlight(code, Prism.languages[lang]!, lang) : escapeHtml(code)
  return sanitizeHighlightHtml(html)
}
