"""Turn heading-anchored sections into citation-ready chunks.

Each chunk carries a stable ``id``, a resolvable ``url#anchor``, a human
citation string, and a breadcrumb trail — the web equivalent of "Chapter N,
pp. X-Y" for content that has section anchors instead of page numbers.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from urllib.parse import urlparse

from .sections import HtmlSection

DEFAULT_MAX_CHUNK_CHARS = 3200
DEFAULT_MIN_CHUNK_CHARS = 40

# Unicode-aware: a "word" is a run of alphanumerics excluding the underscore,
# so CJK headings ("动力学") slugify to themselves while ASCII is unchanged.
_SLUG_PATTERN = re.compile(r"[^\W_]+", re.UNICODE)
# Latin sentences end at .!? + whitespace; CJK sentences end at 。！？； with
# no following space (CJK text has no inter-sentence spacing).
_SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?])\s+|(?<=[。！？；])")
# Clause boundaries: ASCII and fullwidth commas/semicolons/enumeration commas.
_CLAUSE_BOUNDARY = re.compile(r"(?<=[,;])\s+|(?<=[，、；])")
_PARAGRAPH_SPLIT = re.compile(r"\n[ \t]*\n")
_FENCE = "```"
# A fence delimiter line: ``` or ~~~ (3+), optionally with an info string
# ("```python"). Matched against a stripped line.
_FENCE_LINE = re.compile(r"^(`{3,}|~{3,})(.*)$")

_SizeFn = Callable[[str], int]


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
    """Lowercase ``text`` to a Unicode-word slug joined by hyphens.

    ASCII behaves like a ``[a-z0-9]+`` slug ("The 1:1 Model" →
    "the-1-1-model"); CJK words are preserved ("动力学" → "动力学").
    """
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
    length_fn: _SizeFn | None = None,
    overlap: int = 0,
    short_policy: str = "merge",
) -> tuple[Chunk, ...]:
    """Chunk one page's ``sections`` into citable :class:`Chunk` objects.

    Breadcrumbs follow the true heading hierarchy: while iterating sections in
    order, a stack of open ancestor headings is maintained, so an ``<h3>`` under
    an ``<h2>`` cites ``… › h2 › h3`` and entering a new ``<h2>`` closes the
    previous ``<h3>``. The trail is ``[source_title, page_title, *ancestors,
    own heading]`` with empties dropped and adjacent case-insensitive duplicates
    collapsed (dedupes the common ``h1 == page_title`` case).

    ``id`` is derived from the section anchor (falling back to a heading slug
    only when the section has a real heading) so it stays in lock-step with
    ``url#anchor``. Level-0 (pre-heading) sections get no fragment. Ids are
    unique within the page: repeated headings ("Examples" twice) and headings
    that slugify to nothing get an ordinal disambiguator.

    ``length_fn`` reinterprets ``max_chunk_chars``, ``min_chunk_chars`` and
    ``overlap``: when given (e.g. a tiktoken encoder length), all three are
    measured in that function's units instead of characters. ``None`` means
    :func:`len`. ``overlap`` is carved out of ``max_chunk_chars`` — an
    overlapped chunk still respects the maximum.

    Oversized sections are split paragraph-first, then by sentence, clause, and
    finally a hard halving fallback; code fences stay atomic. Small trailing
    parts are folded back to avoid silent content loss. ``short_policy`` governs
    whole sections that fall below ``min_chunk_chars``: ``"merge"`` (default)
    appends them to the previous chunk as long as the merged chunk stays within
    ``max_chunk_chars`` (otherwise they are kept standalone), ``"drop"``
    discards them, ``"keep"`` emits them standalone.
    """
    if overlap < 0 or overlap >= max_chunk_chars:
        raise ValueError("overlap must be >= 0 and < max_chunk_chars")
    if short_policy not in ("merge", "drop", "keep"):
        raise ValueError('short_policy must be "merge", "drop", or "keep"')

    size: _SizeFn = len if length_fn is None else length_fn
    page_slug = slugify(page_title) or slugify(page_url)
    host = _host(page_url)
    chunks: list[Chunk] = []
    open_headings: dict[int, str] = {}
    used_ids: set[str] = set()

    for ordinal, section in enumerate(sections):
        trail, display_heading = _breadcrumbs(
            section, page_title, source_title, open_headings
        )
        anchor = _anchor(section)
        anchor_slug = slugify(anchor)
        if not anchor_slug and section.heading_level > 0:
            # A heading that slugifies to nothing (all punctuation) must not
            # collapse into the page-level id of the pre-heading chunk.
            anchor_slug = f"section-{ordinal}"
        base_id = f"{id_prefix}{page_slug}-{anchor_slug}".strip("-")
        url = f"{page_url}#{anchor}" if anchor else page_url
        citation = " › ".join(trail)
        if host:
            citation = f"{citation} ({host})"
        tags = _tags(trail)

        parts = _split_body(
            section.text,
            max_size=max_chunk_chars,
            min_size=min_chunk_chars,
            size=size,
            overlap=overlap,
        )
        if not parts:
            continue

        if len(parts) == 1 and size(parts[0]) < min_chunk_chars:
            if short_policy == "drop":
                continue
            if short_policy == "merge" and chunks:
                merged = _merge_small(chunks[-1], display_heading, parts[0])
                if size(merged.content) <= max_chunk_chars:
                    chunks[-1] = merged
                    continue
                # Merging would push the previous chunk past the maximum:
                # keep the short section standalone instead.
            # "keep", or "merge" with no previous chunk: emit standalone.

        for index, body in enumerate(parts):
            suffix = "" if index == 0 else f"-{index + 1}"
            chunk_id = _unique_id(f"{base_id}{suffix}", used_ids)
            used_ids.add(chunk_id)
            chunks.append(
                Chunk(
                    id=chunk_id,
                    title=display_heading,
                    url=url,
                    citation=citation,
                    breadcrumbs=trail,
                    parent_title=page_title,
                    parent_url=page_url,
                    tags=tags,
                    content=body,
                )
            )
    return tuple(chunks)


# -- breadcrumbs / metadata ---------------------------------------------------


def _breadcrumbs(
    section: HtmlSection,
    page_title: str,
    source_title: str,
    open_headings: dict[int, str],
) -> tuple[tuple[str, ...], str]:
    """Return the deduped breadcrumb trail and the chunk's display heading."""
    level = section.heading_level
    if level <= 0:
        trail = _dedup_trail([source_title, page_title])
        return trail, page_title

    for lvl in [k for k in open_headings if k >= level]:
        del open_headings[lvl]
    ancestors = [open_headings[k] for k in sorted(open_headings)]
    heading = section.heading_text
    if heading:
        open_headings[level] = heading
    trail = _dedup_trail([source_title, page_title, *ancestors, heading])
    return trail, heading or page_title


def _dedup_trail(parts: list[str]) -> tuple[str, ...]:
    trail: list[str] = []
    for part in parts:
        if not part:
            continue
        if trail and trail[-1].strip().casefold() == part.strip().casefold():
            continue
        trail.append(part)
    return tuple(trail)


def _anchor(section: HtmlSection) -> str:
    """Anchor for the section: real id, else a heading slug — never a bare slug
    for pre-heading content."""
    if section.anchor_id:
        return section.anchor_id
    if section.heading_text:
        return slugify(section.heading_text)
    return ""


def _unique_id(candidate: str, used: set[str]) -> str:
    """Return ``candidate``, ordinal-suffixed if it collides with ``used``."""
    if candidate not in used:
        return candidate
    n = 2
    while f"{candidate}-{n}" in used:
        n += 1
    return f"{candidate}-{n}"


def _tags(trail: tuple[str, ...]) -> tuple[str, ...]:
    tags: set[str] = set()
    for crumb in trail:
        for token in _SLUG_PATTERN.findall(crumb.lower()):
            if len(token) >= 3 or any(ord(ch) > 127 for ch in token):
                tags.add(token)
    return tuple(sorted(tags))


def _merge_small(previous: Chunk, heading: str, body: str) -> Chunk:
    """Fold a whole small section into ``previous`` (short_policy='merge')."""
    if heading and heading.strip().casefold() != previous.title.strip().casefold():
        addition = f"{heading}\n{body}"
    else:
        addition = body
    return replace(previous, content=f"{previous.content}\n\n{addition}")


# -- splitting ----------------------------------------------------------------


def _split_body(
    text: str,
    *,
    max_size: int,
    min_size: int,
    size: _SizeFn,
    overlap: int,
) -> list[str]:
    if not text.strip():
        return []
    pack_max = max_size
    if overlap > 0 and size(text) > max_size:
        # The section will split: reserve room so the prepended overlap tail
        # keeps every chunk within max_size.
        pack_max = max(max_size - overlap, 1)
    units: list[str] = []
    for kind, seg_text in _segment_body(text):
        units.extend(_split_segment(kind, seg_text, pack_max, size))
    parts = _pack(units, "\n\n", pack_max, size)
    parts = _fold_tail(parts, min_size, size)
    if overlap > 0 and len(parts) > 1:
        parts = _apply_overlap(parts, overlap, max_size, size)
    return parts


def _segment_body(text: str) -> list[tuple[str, str]]:
    """Split ``text`` into ordered ("text", …) / ("code", …) segments.

    Blank lines separate prose paragraphs; backtick or tilde fences — with or
    without an info string ("```python") — are captured verbatim as atomic
    code segments (never paragraph- or sentence-split).
    """
    lines = text.split("\n")
    segments: list[tuple[str, str]] = []
    buf: list[str] = []

    def flush_text() -> None:
        block = "\n".join(buf).strip("\n")
        buf.clear()
        if not block.strip():
            return
        for para in _PARAGRAPH_SPLIT.split(block):
            para = para.strip("\n")
            if para.strip():
                segments.append(("text", para))

    i = 0
    n = len(lines)
    while i < n:
        opener = _FENCE_LINE.match(lines[i].strip())
        if opener:
            flush_text()
            marker = opener.group(1)
            fence = [lines[i]]
            i += 1
            while i < n and not _closes_fence(lines[i], marker):
                fence.append(lines[i])
                i += 1
            if i < n:
                fence.append(lines[i])
                i += 1
            segments.append(("code", "\n".join(fence)))
        else:
            buf.append(lines[i])
            i += 1
    flush_text()
    return segments


def _closes_fence(line: str, marker: str) -> bool:
    """Is ``line`` the closing delimiter for a fence opened by ``marker``?"""
    stripped = line.strip()
    return len(stripped) >= len(marker) and set(stripped) == {marker[0]}


def _split_segment(
    kind: str, text: str, max_size: int, size: _SizeFn
) -> list[str]:
    if size(text) <= max_size:
        return [text]
    if kind == "code":
        return _split_code_fence(text, max_size, size)
    return _split_prose(text, max_size, size)


def _split_prose(text: str, max_size: int, size: _SizeFn) -> list[str]:
    sentences = _split_sentences(text)
    return _pack(
        sentences,
        " ",
        max_size,
        size,
        deeper=lambda piece: _split_clauses(piece, max_size, size),
    )


def _split_clauses(text: str, max_size: int, size: _SizeFn) -> list[str]:
    clauses = [c.strip() for c in _CLAUSE_BOUNDARY.split(text) if c.strip()]
    return _pack(
        clauses,
        " ",
        max_size,
        size,
        deeper=lambda piece: _hard_split(piece, max_size, size),
    )


def _hard_split(text: str, max_size: int, size: _SizeFn) -> list[str]:
    """Recursively halve ``text`` until every piece satisfies ``size <= max``."""
    if not text:
        return []
    if size(text) <= max_size or len(text) <= 1:
        return [text]
    mid = len(text) // 2
    return _hard_split(text[:mid], max_size, size) + _hard_split(
        text[mid:], max_size, size
    )


def _split_code_fence(text: str, max_size: int, size: _SizeFn) -> list[str]:
    lines = text.split("\n")
    opener = _FENCE
    closer = _FENCE
    match = _FENCE_LINE.match(lines[0].strip()) if lines else None
    if match:
        # Keep the info string ("```python") on every continuation chunk.
        opener = lines[0].strip()
        closer = match.group(1)
        lines = lines[1:]
        if lines and _closes_fence(lines[-1], match.group(1)):
            lines = lines[:-1]
    groups: list[str] = []
    current: list[str] = []
    for line in lines:
        trial = [*current, line]
        if current and size(_refence(trial, opener, closer)) > max_size:
            groups.append(_refence(current, opener, closer))
            current = [line]
        else:
            current = trial
    if current:
        groups.append(_refence(current, opener, closer))
    return groups


def _refence(lines: list[str], opener: str = _FENCE, closer: str = _FENCE) -> str:
    return f"{opener}\n" + "\n".join(lines) + f"\n{closer}"


def _split_sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENTENCE_BOUNDARY.split(text) if s.strip()]


def _pack(
    pieces: list[str],
    sep: str,
    max_size: int,
    size: _SizeFn,
    deeper: Callable[[str], list[str]] | None = None,
) -> list[str]:
    """Greedily pack ``pieces`` into parts joined by ``sep``, each ``<= max``.

    A single piece larger than ``max_size`` is replaced by ``deeper(piece)``
    (the next finer split level) before packing.
    """
    units: list[str] = []
    for piece in pieces:
        if deeper is not None and size(piece) > max_size:
            units.extend(deeper(piece))
        else:
            units.append(piece)
    parts: list[str] = []
    current = ""
    for unit in units:
        candidate = unit if not current else f"{current}{sep}{unit}"
        if current and size(candidate) > max_size:
            parts.append(current)
            current = unit
        else:
            current = candidate
    if current:
        parts.append(current)
    return parts


def _fold_tail(parts: list[str], min_size: int, size: _SizeFn) -> list[str]:
    """Fold a too-small trailing part into the previous one (no tail loss)."""
    if len(parts) > 1 and size(parts[-1]) < min_size:
        tail = parts.pop()
        parts[-1] = f"{parts[-1]}\n\n{tail}"
    return parts


def _apply_overlap(
    parts: list[str], overlap: int, max_size: int, size: _SizeFn
) -> list[str]:
    result = [parts[0]]
    for i in range(1, len(parts)):
        prev, cur = parts[i - 1], parts[i]
        if _starts_with_fence(cur):
            result.append(cur)
            continue
        sentences = _overlap_tail(prev, overlap, size)
        # Never let the prepended tail push the chunk past max_size.
        while sentences and size(f"{' '.join(sentences)} {cur}") > max_size:
            sentences = sentences[1:]
        tail = " ".join(sentences)
        result.append(f"{tail} {cur}" if tail else cur)
    return result


def _overlap_tail(text: str, overlap: int, size: _SizeFn) -> list[str]:
    """Trailing sentences of ``text`` to repeat, bounded by ``overlap``.

    Only the prose after the last fence delimiter line is considered, so code
    is never re-flowed into the tail; the tail is also capped at half the
    previous part so a chunk can never fully contain its predecessor.
    """
    lines = text.split("\n")
    region = text
    for index in range(len(lines) - 1, -1, -1):
        if _FENCE_LINE.match(lines[index].strip()):
            region = "\n".join(lines[index + 1 :])
            break
    budget = min(overlap, size(text) // 2)
    chosen: list[str] = []
    for sentence in reversed(_split_sentences(region)):
        trial = [sentence, *chosen]
        if size(" ".join(trial)) > budget:
            break
        chosen = trial
    return chosen


def _starts_with_fence(text: str) -> bool:
    first = text.lstrip().split("\n", 1)[0]
    return _FENCE_LINE.match(first.strip()) is not None


def _host(url: str) -> str:
    netloc = urlparse(url).netloc
    return netloc.removeprefix("www.")
