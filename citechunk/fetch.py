"""Fetch pages over HTTP and extract links — standard library only.

Networking uses ``urllib`` so the package has no runtime dependencies. The core
chunking pipeline works on HTML strings, so fetching is entirely optional.
Includes retrying fetches, sitemap.xml parsing, and a robots.txt cache.
"""

from __future__ import annotations

import logging
import time
import urllib.error
import urllib.request
import urllib.robotparser
from collections import deque
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse
from xml.etree import ElementTree

from .sections import extract_sections

logger = logging.getLogger(__name__)

DEFAULT_USER_AGENT = "citechunk (+https://github.com/XinyangWuEthz/citechunk)"
DEFAULT_TIMEOUT = 30.0


@dataclass(frozen=True)
class FetchedPage:
    url: str
    title: str
    html: str
    # "html" or "markdown"; selects the section extractor in build_records.
    kind: str = "html"


@dataclass(frozen=True)
class SitemapResult:
    page_urls: tuple[str, ...]
    sitemap_urls: tuple[str, ...]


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

    ``base_url`` should be the URL of the document the links were found on;
    relative hrefs resolve against it with standard URL semantics (a path
    ending in a filename resolves siblings, a bare host resolves from the
    root). If ``container_id`` is given, only links inside the element with
    that ``id`` are collected (useful to skip header/footer nav on a sitemap
    page). If ``same_host`` is true, only links on ``base_url``'s host are
    kept.
    """
    parser = _LinkParser(container_id)
    parser.feed(html)
    parser.close()
    host = urlparse(base_url).netloc
    links: list[str] = []
    seen: set[str] = set()
    for href in parser.hrefs:
        absolute = urljoin(base_url, href)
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
    retries: int = 2,
    backoff: float = 0.5,
) -> str:
    """Fetch ``url`` and return its decoded body (follows redirects).

    Transient failures (HTTP >= 500, HTTP 429, network errors, timeouts) are
    retried up to ``retries`` times with exponential backoff; any other HTTP
    error is raised immediately. Only ``http``/``https`` URLs are fetched —
    anything else (``file://``, ``ftp://``, ``data:`` — e.g. planted in a
    hostile sitemap) raises :class:`ValueError`.
    """
    if urlparse(url).scheme not in ("http", "https"):
        raise ValueError(f"refusing to fetch non-HTTP(S) URL: {url!r}")
    if retries < 0:
        raise ValueError("retries must be >= 0")
    request = urllib.request.Request(url, headers={"User-Agent": user_agent})
    last_error: Exception | None = None
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw: bytes = response.read()
                charset: str = response.headers.get_content_charset() or "utf-8"
            return raw.decode(charset, errors="replace")
        # HTTPError subclasses URLError, so it must be checked first.
        except urllib.error.HTTPError as error:
            if error.code < 500 and error.code != 429:
                raise
            last_error = error
        except (urllib.error.URLError, TimeoutError) as error:
            last_error = error
        if attempt < retries:
            delay = backoff * 2**attempt
            logger.warning(
                "fetch of %s failed (%s); retrying in %.1fs", url, last_error, delay
            )
            time.sleep(delay)
    assert last_error is not None
    raise last_error


def _local_name(tag: str) -> str:
    """Strip any ``{namespace}`` prefix from an ElementTree tag."""
    return tag.rsplit("}", 1)[-1]


def parse_sitemap(xml_text: str) -> SitemapResult:
    """Parse sitemap XML into page URLs and child sitemap URLs.

    Matches elements by local name, so documents with the standard sitemap
    namespace, another namespace, or none at all are all handled. ``<loc>``
    values with a non-HTTP(S) scheme are dropped: a sitemap is remote input
    and must not be able to point the crawler at ``file://`` and friends.
    """
    try:
        root = ElementTree.fromstring(xml_text)
    except ElementTree.ParseError as error:
        raise ValueError(f"not a valid sitemap XML document: {error}") from error
    page_urls: list[str] = []
    sitemap_urls: list[str] = []
    for element in root.iter():
        name = _local_name(element.tag)
        if name not in ("url", "sitemap"):
            continue
        for child in element:
            if _local_name(child.tag) != "loc":
                continue
            loc = (child.text or "").strip()
            if not loc:
                continue
            if urlparse(loc).scheme not in ("http", "https"):
                logger.warning("skipping non-HTTP(S) sitemap loc %r", loc)
                continue
            (page_urls if name == "url" else sitemap_urls).append(loc)
    return SitemapResult(page_urls=tuple(page_urls), sitemap_urls=tuple(sitemap_urls))


def looks_like_sitemap(text: str) -> bool:
    """Cheap sniff: does ``text`` start out like a sitemap XML document?"""
    head = text[:1024]
    return "<urlset" in head or "<sitemapindex" in head


def fetch_sitemap_urls(
    url: str,
    *,
    timeout: float = DEFAULT_TIMEOUT,
    user_agent: str = DEFAULT_USER_AGENT,
    retries: int = 2,
    max_depth: int = 3,
) -> tuple[str, ...]:
    """Fetch a sitemap and return de-duplicated page URLs in encounter order.

    Child sitemaps (``<sitemapindex>``) are followed breadth-first; the root
    counts as level 1 and levels beyond ``max_depth`` are ignored. A seen-set
    on sitemap URLs guards against self-referencing indexes.
    """
    pages: list[str] = []
    seen_pages: set[str] = set()
    seen_sitemaps: set[str] = {url}
    queue: deque[tuple[str, int]] = deque([(url, 1)])
    while queue:
        sitemap_url, depth = queue.popleft()
        text = fetch_html(
            sitemap_url, timeout=timeout, user_agent=user_agent, retries=retries
        )
        result = parse_sitemap(text)
        for page in result.page_urls:
            if page not in seen_pages:
                seen_pages.add(page)
                pages.append(page)
        if depth >= max_depth:
            continue
        for child in result.sitemap_urls:
            if child not in seen_sitemaps:
                seen_sitemaps.add(child)
                queue.append((child, depth + 1))
    return tuple(pages)


class RobotsCache:
    """Per-host robots.txt cache; a missing or unreachable file is permissive."""

    def __init__(self, user_agent: str, *, timeout: float = DEFAULT_TIMEOUT) -> None:
        self._user_agent = user_agent
        self._timeout = timeout
        # None means "no usable robots.txt": allow everything for that host.
        self._parsers: dict[str, urllib.robotparser.RobotFileParser | None] = {}

    def allowed(self, url: str) -> bool:
        """Return whether ``url`` may be fetched per its host's robots.txt."""
        parsed = urlparse(url)
        host = f"{parsed.scheme}://{parsed.netloc}"
        if host not in self._parsers:
            self._parsers[host] = self._load(host)
        parser = self._parsers[host]
        if parser is None:
            return True
        return parser.can_fetch(self._user_agent, url)

    def _load(self, host: str) -> urllib.robotparser.RobotFileParser | None:
        robots_url = f"{host}/robots.txt"
        try:
            # Module-level fetch_html on purpose, so tests can monkeypatch it.
            text = fetch_html(
                robots_url,
                timeout=self._timeout,
                user_agent=self._user_agent,
                retries=0,
            )
        except urllib.error.HTTPError as error:
            if error.code >= 500:
                logger.warning("robots.txt fetch failed for %s: %s", host, error)
            return None
        except (urllib.error.URLError, TimeoutError) as error:
            logger.warning("robots.txt fetch failed for %s: %s", host, error)
            return None
        parser = urllib.robotparser.RobotFileParser()
        parser.parse(text.splitlines())
        return parser


def page_title(html: str, fallback: str) -> str:
    """Return the first ``<h1>`` text, or ``fallback`` if none is found."""
    for section in extract_sections(html):
        if section.heading_level == 1 and section.heading_text:
            return section.heading_text
    return fallback
