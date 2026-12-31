"""Fetches an internal service's status page for the dashboard's status checker.

The checker is only meant to reach services on the company intranet, so it refuses any URL
whose host is not on the allow-list in settings.CHECK_ALLOWED_HOSTS.
"""
import codecs
import http.client
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from django.conf import settings


class CheckError(Exception):
    pass


@dataclass
class StatusResult:
    url: str
    status: int
    content_type: str
    body: str


def fetch_status(url):
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise CheckError("Only http and https links can be checked.")
    if parts.hostname not in settings.CHECK_ALLOWED_HOSTS:
        raise CheckError("The status checker only works for the intranet.corp dashboard.")

    request = Request(url, headers={"User-Agent": "InternalTools-StatusCheck/1.0"})
    try:
        with urlopen(request, timeout=settings.CHECK_TIMEOUT) as response:
            body = response.read(settings.CHECK_MAX_BYTES)
            status = response.status
            final_url = response.geturl()
            content_type = response.headers.get_content_type()
            charset = response.headers.get_content_charset() or "utf-8"
    except HTTPError as exc:
        raise CheckError(f"The service answered with status {exc.code}.") from exc
    except (URLError, OSError, ValueError, http.client.HTTPException) as exc:
        raise CheckError("The service could not be reached.") from exc

    try:
        codecs.lookup(charset)
    except LookupError:
        charset = "utf-8"
    text = body.decode(charset, errors="replace")
    return StatusResult(url=final_url, status=status, content_type=content_type, body=text)
