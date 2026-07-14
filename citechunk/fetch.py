"""Fetch pages over HTTP and extract links — standard library only.

Networking uses ``urllib`` so the package has no runtime dependencies. The core
chunking pipeline works on HTML strings, so fetching is entirely optional.
"""

from __future__ import annotations

import logging
import urllib.request
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

from .sections import extract_sections

logger = logging.getLogger(__name__)

DEFAULT_USER_AGENT = "citechunk (+https://github.com/XinyangWuEthz/citechunk)"
DEFAULT_TIMEOUT = 30.0


@dataclass(frozen=True)
class FetchedPage:
    url: str
    title: str
    html: str


class _LinkParser(HTMLParser):
    def __init__(self, container_id: str | None) -> None:
        super().__init__(convert_charrefs=True)
        self.hrefs: list[str] = []
        self._container_id = container_id
        self._container_tag: str | None = None
        self._depth = 0
        self._inside = container_id is None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        if self._container_id is not None and not self._inside:
            if attr_map.get("id") == self._container_id:
                self._inside = True
                self._container_tag = tag
                self._depth = 1
            return
        if not self._inside:
            return
        if self._container_id is not None and tag == self._container_tag:
            self._depth += 1
        if tag == "a":
            href = attr_map.get("href")
            if href is not None:
                self.hrefs.append(href)

    def handle_endtag(self, tag: str) -> None:
        if (
            self._container_id is not None
            and self._inside
            and tag == self._container_tag
        ):
            self._depth -= 1
            if self._depth == 0:
                self._inside = False


def parse_links(
    html: str,
    base_url: str,
    *,
    container_id: str | None = None,
    same_host: bool = True,
) -> tuple[str, ...]:
    """Return absolute, de-duplicated links found in ``html``.

    If ``container_id`` is given, only links inside the element with that ``id``
    are collected (useful to skip header/footer nav on a sitemap page). If
    ``same_host`` is true, only links on ``base_url``'s host are kept.
    """
    parser = _LinkParser(container_id)
    parser.feed(html)
    parser.close()
    host = urlparse(base_url).netloc
    links: list[str] = []
    seen: set[str] = set()
    for href in parser.hrefs:
        absolute = urljoin(base_url + "/", href)
        parsed = urlparse(absolute)
        if parsed.scheme not in {"http", "https"}:
            continue
        if same_host and parsed.netloc != host:
            continue
        if absolute in seen:
            continue
        seen.add(absolute)
        links.append(absolute)
    return tuple(links)


def fetch_html(
    url: str,
    *,
    timeout: float = DEFAULT_TIMEOUT,
    user_agent: str = DEFAULT_USER_AGENT,
) -> str:
    """Fetch ``url`` and return its decoded body (follows redirects)."""
    request = urllib.request.Request(url, headers={"User-Agent": user_agent})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = response.read()
        charset = response.headers.get_content_charset() or "utf-8"
    return raw.decode(charset, errors="replace")


def page_title(html: str, fallback: str) -> str:
    """Return the first ``<h1>`` text, or ``fallback`` if none is found."""
    for section in extract_sections(html):
        if section.heading_level == 1 and section.heading_text:
            return section.heading_text
    return fallback
