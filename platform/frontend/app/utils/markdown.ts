import MarkdownIt from 'markdown-it'
import { sanitizeMarkdownHtml } from './sanitize'

// Raw HTML in markdown is escaped (html: false), and the output is sanitised again.
const md = new MarkdownIt({ html: false, linkify: true, breaks: false, typographer: false })

export function renderMarkdown(source: string | null | undefined): string {
  if (!source) return ''
  return sanitizeMarkdownHtml(md.render(source))
}
