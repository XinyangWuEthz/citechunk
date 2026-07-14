"""Turn heading-anchored sections into citation-ready chunks.

Each chunk carries a stable ``id``, a resolvable ``url#anchor``, a human
citation string, and a breadcrumb trail — the web equivalent of "Chapter N,
pp. X-Y" for content that has section anchors instead of page numbers.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlparse

from .sections import HtmlSection

DEFAULT_MAX_CHUNK_CHARS = 3200
DEFAULT_MIN_CHUNK_CHARS = 40

_SLUG_PATTERN = re.compile(r"[a-z0-9]+")
_SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?])\s+")


@dataclass(frozen=True)
class Chunk:
    """A retrieval unit with a first-class, resolvable citation."""

    id: str
    title: str
    url: str
    citation: str
    breadcrumbs: tuple[str, ...]
    parent_title: str
    parent_url: str
    tags: tuple[str, ...]
    content: str


def slugify(text: str) -> str:
    """Lowercase ``text`` to a ``[a-z0-9]+`` slug joined by hyphens."""
    return "-".join(_SLUG_PATTERN.findall(text.lower()))


def chunk_page(
    sections: tuple[HtmlSection, ...],
    *,
    page_url: str,
    page_title: str,
    source_title: str = "",
    id_prefix: str = "",
    max_chunk_chars: int = DEFAULT_MAX_CHUNK_CHARS,
    min_chunk_chars: int = DEFAULT_MIN_CHUNK_CHARS,
) -> tuple[Chunk, ...]:
    """Chunk one page's ``sections`` into citable :class:`Chunk` objects.

    ``id`` is derived from the section anchor (falling back to a heading slug)
    so it stays in lock-step with ``url#anchor``. Sections larger than
    ``max_chunk_chars`` are split on sentence boundaries; sections shorter than
    ``min_chunk_chars`` are dropped.
    """
    page_slug = slugify(page_title) or slugify(page_url)
    host = _host(page_url)
    chunks: list[Chunk] = []
    for section in sections:
        heading = section.heading_text or page_title
        breadcrumbs = tuple(
            part for part in (source_title, page_title, heading) if part
        )
        anchor = section.anchor_id or slugify(heading)
        base_id = f"{id_prefix}{page_slug}-{slugify(anchor)}".strip("-")
        for index, body in enumerate(_split_body(section.text, max_chunk_chars)):
            if len(body) < min_chunk_chars:
                continue
            suffix = "" if index == 0 else f"-{index + 1}"
            chunks.append(
                Chunk(
                    id=f"{base_id}{suffix}",
                    title=heading,
                    url=f"{page_url}#{anchor}" if anchor else page_url,
                    citation=_citation(source_title, page_title, heading, host),
                    breadcrumbs=breadcrumbs,
                    parent_title=page_title,
                    parent_url=page_url,
                    tags=_tags(breadcrumbs),
                    content=body,
                )
            )
    return tuple(chunks)


def _citation(source_title: str, page_title: str, heading: str, host: str) -> str:
    trail = " › ".join(part for part in (source_title, page_title, heading) if part)
    return f"{trail} ({host})" if host else trail


def _split_body(text: str, max_chunk_chars: int) -> tuple[str, ...]:
    if len(text) <= max_chunk_chars:
        return (text,) if text else ()
    sentences = _SENTENCE_BOUNDARY.split(text)
    parts: list[str] = []
    current = ""
    for sentence in sentences:
        candidate = f"{current} {sentence}".strip()
        if len(candidate) > max_chunk_chars and current:
            parts.append(current)
            current = sentence
        else:
            current = candidate
    if current:
        parts.append(current)
    return tuple(parts)


def _tags(breadcrumbs: tuple[str, ...]) -> tuple[str, ...]:
    tags: set[str] = set()
    for crumb in breadcrumbs:
        for token in _SLUG_PATTERN.findall(crumb.lower()):
            if len(token) >= 3:
                tags.add(token)
    return tuple(sorted(tags))


def _host(url: str) -> str:
    netloc = urlparse(url).netloc
    return netloc.removeprefix("www.")
