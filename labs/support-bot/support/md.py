"""A tiny, safe Markdown-to-HTML renderer for showing the model's reply.

The model answers in Markdown. We HTML-escape the text FIRST, then add a small set of formatting
tags, so no HTML (or script) from the model or from attacker-controlled content can ever reach the
page as live markup — only the intended bug of each lab is exploitable, never an incidental XSS.
Supports: # headings, **bold**, *italic*, `code`, blockquotes, and -/1. lists; blank lines
separate paragraphs and single newlines become <br>.
"""
import html
import re

from django.utils.safestring import mark_safe


def _inline(s):
    # s is already HTML-escaped; only add safe tags around literal markers.
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<!\*)\*([^*\s][^*]*)\*(?!\*)", r"<em>\1</em>", s)
    return s


def render(text):
    out = []
    para = []
    in_ul = in_ol = False

    def flush_para():
        if para:
            out.append("<p>" + "<br>".join(para) + "</p>")
            para.clear()

    def close_lists():
        nonlocal in_ul, in_ol
        if in_ul:
            out.append("</ul>")
            in_ul = False
        if in_ol:
            out.append("</ol>")
            in_ol = False

    for line in html.escape(text or "").split("\n"):
        st = line.strip()
        heading = re.match(r"(#{1,6})\s+(.*)", st)
        ul = re.match(r"[-*]\s+(.*)", st)
        ol = re.match(r"\d+\.\s+(.*)", st)
        quote = re.match(r"&gt;\s?(.*)", st)  # '>' is escaped to '&gt;'
        if heading:
            flush_para(); close_lists()
            lvl = len(heading.group(1))
            out.append(f"<h{lvl}>{_inline(heading.group(2))}</h{lvl}>")
        elif ul:
            flush_para()
            if not in_ul:
                close_lists(); out.append("<ul>"); in_ul = True
            out.append(f"<li>{_inline(ul.group(1))}</li>")
        elif ol:
            flush_para()
            if not in_ol:
                close_lists(); out.append("<ol>"); in_ol = True
            out.append(f"<li>{_inline(ol.group(1))}</li>")
        elif quote:
            flush_para(); close_lists()
            out.append(f"<blockquote>{_inline(quote.group(1))}</blockquote>")
        elif st == "":
            flush_para(); close_lists()
        else:
            para.append(_inline(st))

    flush_para(); close_lists()
    return mark_safe("\n".join(out))
