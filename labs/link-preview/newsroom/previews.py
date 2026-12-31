"""Fetches a web page and extracts a title and a short text snippet for a preview card."""
import codecs
import http.client
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from django.conf import settings


class PreviewError(Exception):
    pass


@dataclass
class Preview:
    url: str
    status: int
    content_type: str
    title: str
    snippet: str


class _PageText(HTMLParser):
    """Collects the <title> and the visible text of an HTML page."""

    SKIP = {"script", "style", "noscript", "template"}

    def __init__(self):
        super().__init__()
        self.title = ""
        self.text = []
        self._stack = []

    def handle_starttag(self, tag, attrs):
        self._stack.append(tag)

    def handle_endtag(self, tag):
        if tag in self._stack:
            while self._stack.pop() != tag:
                pass

    def handle_data(self, data):
        if "title" in self._stack:
            self.title += data
        elif not self.SKIP.intersection(self._stack):
            self.text.append(data)


def _decode(body, charset):
    try:
        codecs.lookup(charset)
    except LookupError:
        charset = "utf-8"
    return body.decode(charset, errors="replace")


def fetch_preview(url):
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise PreviewError("Only http and https links can be previewed.")

    request = Request(url, headers={"User-Agent": "NewsroomLinkPreview/1.0"})
    try:
        with urlopen(request, timeout=settings.PREVIEW_TIMEOUT) as response:
            body = response.read(settings.PREVIEW_MAX_BYTES)
            status = response.status
            final_url = response.geturl()
            content_type = response.headers.get_content_type()
            charset = response.headers.get_content_charset() or "utf-8"
    except HTTPError as exc:
        raise PreviewError(f"The site answered with status {exc.code}.") from exc
    except (URLError, OSError, ValueError, http.client.HTTPException) as exc:
        raise PreviewError("The link could not be reached.") from exc

    text = _decode(body, charset)
    title = ""
    if content_type == "text/html":
        page = _PageText()
        page.feed(text)
        title, text = page.title, " ".join(page.text)

    snippet = " ".join(text.split())
    limit = settings.PREVIEW_SNIPPET_CHARS
    if len(snippet) > limit:
        snippet = snippet[:limit].rstrip() + "..."
    return Preview(
        url=final_url,
        status=status,
        content_type=content_type,
        title=" ".join(title.split()) or parts.hostname or final_url,
        snippet=snippet,
    )
