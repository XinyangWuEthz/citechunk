"""High-level orchestration: a :class:`~citechunk.sources.Source` to records."""

from __future__ import annotations

import json
import logging
from collections.abc import Iterable
from pathlib import Path

from .boilerplate import drop_boilerplate
from .chunker import chunk_page
from .fetch import (
    DEFAULT_TIMEOUT,
    DEFAULT_USER_AGENT,
    FetchedPage,
    fetch_html,
    page_title,
    parse_links,
)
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
    """Return the page URLs for ``source`` (explicit list or via its sitemap)."""
    if source.urls:
        return source.urls
    if source.sitemap_url:
        html = fetch_html(source.sitemap_url, timeout=timeout, user_agent=user_agent)
        return parse_links(html, source.base_url, container_id=source.link_container_id)
    raise ValueError(f"source {source.title!r} has neither 'urls' nor 'sitemap_url'")


def fetch_pages(
    source: Source,
    *,
    timeout: float = DEFAULT_TIMEOUT,
    user_agent: str = DEFAULT_USER_AGENT,
) -> tuple[FetchedPage, ...]:
    """Fetch every page for ``source``, deriving each page title from its H1."""
    urls = resolve_page_urls(source, timeout=timeout, user_agent=user_agent)
    pages: list[FetchedPage] = []
    for url in urls:
        html = fetch_html(url, timeout=timeout, user_agent=user_agent)
        pages.append(FetchedPage(url=url, title=page_title(html, url), html=html))
        logger.info("fetched %s (%d bytes)", url, len(html))
    return tuple(pages)


def build_records(
    pages: Iterable[FetchedPage], source: Source
) -> list[dict[str, object]]:
    """Chunk ``pages`` into de-duplicated, boilerplate-filtered records."""
    records: list[dict[str, object]] = []
    seen: set[str] = set()
    for page in pages:
        sections = extract_sections(page.html)
        chunks = chunk_page(
            sections,
            page_url=page.url,
            page_title=page.title,
            source_title=source.title,
            id_prefix=source.id_prefix,
            max_chunk_chars=source.max_chunk_chars,
            min_chunk_chars=source.min_chunk_chars,
        )
        for chunk in chunks:
            if chunk.id in seen:
                continue
            seen.add(chunk.id)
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
) -> list[dict[str, object]]:
    """Fetch and chunk ``source`` end-to-end into records."""
    pages = fetch_pages(source, timeout=timeout, user_agent=user_agent)
    return build_records(pages, source)


def write_corpus(records: Iterable[dict[str, object]], out_path: Path | str) -> None:
    """Write ``records`` to ``out_path`` as ``{"version": 1, "records": [...]}``."""
    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"version": 1, "records": list(records)}
    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
