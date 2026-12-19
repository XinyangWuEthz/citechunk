"""citechunk — turn hierarchical HTML into citation-ready chunks for RAG.

Each chunk carries a stable id, a resolvable ``url#anchor``, a human-readable
citation, and a breadcrumb trail, so a retrieval-augmented assistant can *cite*
its sources instead of only answering from them. Standard library only.
"""

from __future__ import annotations

from .adapters import (
    chunk_to_langchain_document,
    chunk_to_llamaindex_node,
    record_to_langchain_document,
    record_to_llamaindex_node,
)
from .boilerplate import BoilerplateConfig, boilerplate_key, drop_boilerplate
from .chunker import (
    DEFAULT_MAX_CHUNK_CHARS,
    DEFAULT_MIN_CHUNK_CHARS,
    Chunk,
    chunk_page,
    slugify,
)
from .fetch import (
    DEFAULT_TIMEOUT,
    DEFAULT_USER_AGENT,
    FetchedPage,
    RobotsCache,
    SitemapResult,
    fetch_html,
    fetch_sitemap_urls,
    looks_like_sitemap,
    page_title,
    parse_links,
    parse_sitemap,
)
from .markdown import extract_sections_markdown
from .pipeline import (
    build_records,
    fetch_pages,
    ingest_source,
    resolve_page_urls,
    write_corpus,
)
from .records import chunk_to_record
from .sections import HtmlSection, extract_sections
from .sources import Source, load_sources

__version__ = "0.2.1"

__all__ = [
    "DEFAULT_MAX_CHUNK_CHARS",
    "DEFAULT_MIN_CHUNK_CHARS",
    "DEFAULT_TIMEOUT",
    "DEFAULT_USER_AGENT",
    "BoilerplateConfig",
    "Chunk",
    "FetchedPage",
    "HtmlSection",
    "RobotsCache",
    "SitemapResult",
    "Source",
    "__version__",
    "boilerplate_key",
    "build_records",
    "chunk_page",
    "chunk_to_langchain_document",
    "chunk_to_llamaindex_node",
    "chunk_to_record",
    "drop_boilerplate",
    "extract_sections",
    "extract_sections_markdown",
    "fetch_html",
    "fetch_pages",
    "fetch_sitemap_urls",
    "ingest_source",
    "load_sources",
    "looks_like_sitemap",
    "page_title",
    "parse_links",
    "parse_sitemap",
    "record_to_langchain_document",
    "record_to_llamaindex_node",
    "resolve_page_urls",
    "slugify",
    "write_corpus",
]
