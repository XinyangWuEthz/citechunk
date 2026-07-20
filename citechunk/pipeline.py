"""High-level orchestration: a :class:`~citechunk.sources.Source` to records."""

from __future__ import annotations

import hashlib
import json
import logging
import time
from collections.abc import Callable, Iterable
from dataclasses import replace
from pathlib import Path

from .boilerplate import drop_boilerplate
from .chunker import chunk_page
from .fetch import (
    DEFAULT_TIMEOUT,
    DEFAULT_USER_AGENT,
    FetchedPage,
    RobotsCache,
    fetch_html,
    fetch_sitemap_urls,
    looks_like_sitemap,
    page_title,
    parse_links,
)
from .markdown import extract_sections_markdown
from .records import chunk_to_record
from .sections import extract_sections
from .sources import Source

logger = logging.getLogger(__name__)


def resolve_page_urls(
    source: Source,
    *,
    timeout: float = DEFAULT_TIMEOUT,
    user_agent: str = DEFAULT_USER_AGENT,
) -> tuple[str, ...]:
    """Return the page URLs for ``source``.

    Precedence: the explicit ``urls`` list; else ``sitemap_url``, which is
    treated as a real sitemap.xml (walked via :func:`fetch_sitemap_urls`) when
    it ends with ``.xml`` or its body sniffs as sitemap XML, and as an HTML
    page whose links enumerate the content otherwise. Relative links on that
    HTML page resolve against ``sitemap_url`` itself (the document they were
    found on), with ``same_host`` filtering on its host.
    """
    if source.urls:
        return source.urls
    if source.sitemap_url:
        if source.sitemap_url.endswith(".xml"):
            return fetch_sitemap_urls(
                source.sitemap_url,
                timeout=timeout,
                user_agent=user_agent,
                retries=source.retries,
            )
        body = fetch_html(
            source.sitemap_url,
            timeout=timeout,
            user_agent=user_agent,
            retries=source.retries,
        )
        if looks_like_sitemap(body):
            return fetch_sitemap_urls(
                source.sitemap_url,
                timeout=timeout,
                user_agent=user_agent,
                retries=source.retries,
            )
        # Relative links must resolve against the page they were found on,
        # which is the sitemap page — not necessarily base_url.
        return parse_links(
            body, source.sitemap_url, container_id=source.link_container_id
        )
    raise ValueError(f"source {source.title!r} has neither 'urls' nor 'sitemap_url'")


def _cache_path(cache_dir: Path, url: str) -> Path:
    return cache_dir / (hashlib.sha256(url.encode("utf-8")).hexdigest() + ".html")


def fetch_pages(
    source: Source,
    *,
    timeout: float = DEFAULT_TIMEOUT,
    user_agent: str = DEFAULT_USER_AGENT,
    cache_dir: str | None = None,
    refresh: bool = False,
) -> tuple[FetchedPage, ...]:
    """Fetch every page for ``source``, deriving each page title from its H1.

    URLs disallowed by robots.txt are skipped (unless
    ``source.respect_robots`` is false), ``source.delay`` seconds are slept
    between consecutive requests, and fetched HTML is cached under
    ``cache_dir`` (or ``source.cache_dir``) keyed by the URL's SHA-256 —
    ``refresh`` forces a refetch.
    """
    urls = resolve_page_urls(source, timeout=timeout, user_agent=user_agent)
    robots = RobotsCache(user_agent, timeout=timeout) if source.respect_robots else None
    effective_cache = cache_dir or source.cache_dir
    cache = Path(effective_cache) if effective_cache else None
    pages: list[FetchedPage] = []
    fetched_before = False
    for url in urls:
        if robots is not None and not robots.allowed(url):
            logger.warning("skipping %s (disallowed by robots.txt)", url)
            continue
        cached = _cache_path(cache, url) if cache is not None else None
        if cached is not None and cached.exists() and not refresh:
            logger.info("cache hit for %s", url)
            html = cached.read_text(encoding="utf-8")
        else:
            if cached is not None:
                logger.info("cache miss for %s", url)
            if fetched_before and source.delay > 0:
                time.sleep(source.delay)
            html = fetch_html(
                url, timeout=timeout, user_agent=user_agent, retries=source.retries
            )
            fetched_before = True
            if cached is not None:
                cached.parent.mkdir(parents=True, exist_ok=True)
                cached.write_text(html, encoding="utf-8")
        pages.append(FetchedPage(url=url, title=page_title(html, url), html=html))
        logger.info("fetched %s (%d bytes)", url, len(html))
    return tuple(pages)


def build_records(
    pages: Iterable[FetchedPage],
    source: Source,
    *,
    length_fn: Callable[[str], int] | None = None,
) -> list[dict[str, object]]:
    """Chunk ``pages`` into de-duplicated, boilerplate-filtered records.

    Pages with ``kind == "markdown"`` are sectioned with the Markdown
    extractor; everything else goes through the HTML extractor.

    Exact duplicates (same id, url, and content — e.g. the same URL listed
    twice) are dropped. Distinct chunks that merely collide on id (two pages
    with the same title, say) are kept, with an ordinal suffix appended to
    the later id so no content is silently lost.
    """
    records: list[dict[str, object]] = []
    seen_chunks: set[tuple[str, str, str]] = set()
    used_ids: set[str] = set()
    for page in pages:
        if page.kind == "markdown":
            sections = extract_sections_markdown(page.html)
        else:
            sections = extract_sections(page.html)
        chunks = chunk_page(
            sections,
            page_url=page.url,
            page_title=page.title,
            source_title=source.title,
            id_prefix=source.id_prefix,
            max_chunk_chars=source.max_chunk_chars,
            min_chunk_chars=source.min_chunk_chars,
            length_fn=length_fn,
            overlap=source.overlap,
            short_policy=source.short_policy,
        )
        for chunk in chunks:
            key = (chunk.id, chunk.url, chunk.content)
            if key in seen_chunks:
                continue
            seen_chunks.add(key)
            if chunk.id in used_ids:
                n = 2
                while f"{chunk.id}-{n}" in used_ids:
                    n += 1
                chunk = replace(chunk, id=f"{chunk.id}-{n}")
            used_ids.add(chunk.id)
            records.append(chunk_to_record(chunk, source.metadata))
    before = len(records)
    kept = drop_boilerplate(records, source.boilerplate_config())
    if len(kept) != before:
        logger.info("dropped %d boilerplate records", before - len(kept))
    return kept


def ingest_source(
    source: Source,
    *,
    timeout: float = DEFAULT_TIMEOUT,
    user_agent: str = DEFAULT_USER_AGENT,
    cache_dir: str | None = None,
    refresh: bool = False,
    length_fn: Callable[[str], int] | None = None,
) -> list[dict[str, object]]:
    """Fetch and chunk ``source`` end-to-end into records."""
    pages = fetch_pages(
        source,
        timeout=timeout,
        user_agent=user_agent,
        cache_dir=cache_dir,
        refresh=refresh,
    )
    return build_records(pages, source, length_fn=length_fn)


def write_corpus(records: Iterable[dict[str, object]], out_path: Path | str) -> None:
    """Write ``records`` to ``out_path``.

    A ``.jsonl`` suffix writes JSON Lines — one record object per line, with
    no version wrapper. Any other suffix writes the versioned document
    ``{"version": 1, "records": [...]}``.
    """
    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix == ".jsonl":
        lines = [json.dumps(record, ensure_ascii=False) for record in records]
        # An empty record list yields a genuinely empty file, not a lone "\n"
        # (a blank line breaks line-by-line JSONL consumers).
        path.write_text("".join(line + "\n" for line in lines), encoding="utf-8")
        return
    payload = {"version": 1, "records": list(records)}
    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
