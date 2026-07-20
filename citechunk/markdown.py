"""Split Markdown into heading-anchored sections for the chunking pipeline.

Line-based parser producing the same :class:`HtmlSection` values as the HTML
extractor, so Markdown feeds the rest of the pipeline unchanged. YAML
frontmatter is skipped, fenced code blocks are kept verbatim (nothing inside
them is a heading), and both ATX and setext headings start new sections.
Anchors use an approximation of GitHub's heading-slug algorithm.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .sections import HtmlSection

_ATX_HEADING = re.compile(r"^(#{1,6})[ \t]+(.*)$")
_CLOSING_HASHES = re.compile(r"[ \t]+#+[ \t]*$")
_NON_SLUG_CHARS = re.compile(r"[^\w -]")


@dataclass
class _RawSection:
    heading_level: int
    heading_text: str
    anchor_id: str
    body: list[str] = field(default_factory=list)


def _slugify_heading(heading: str) -> str:
    """GitHub-style slug (approximation): keep word chars, spaces to hyphens."""
    cleaned = _NON_SLUG_CHARS.sub("", heading.strip().lower())
    return cleaned.replace(" ", "-")


def _anchor(heading: str, slug_counts: dict[str, int], used: set[str]) -> str:
    slug = _slugify_heading(heading)
    if not slug:
        return ""
    seen = slug_counts.get(slug, 0)
    candidate = f"{slug}-{seen}" if seen else slug
    while candidate in used:
        # A suffixed duplicate may collide with a genuine "Foo-1" heading;
        # keep counting until the anchor is actually free.
        seen += 1
        candidate = f"{slug}-{seen}"
    slug_counts[slug] = seen + 1
    used.add(candidate)
    return candidate


def _setext_level(line: str) -> int | None:
    stripped = line.strip()
    if stripped and set(stripped) == {"="}:
        return 1
    if stripped and set(stripped) == {"-"}:
        return 2
    return None


def _atx_heading_text(raw: str) -> str:
    return _CLOSING_HASHES.sub("", raw.strip()).strip()


def _append_body(body: list[str], line: str) -> None:
    stripped = line.rstrip()
    # Drop section-leading blanks and collapse blank-line runs to one.
    if not stripped and (not body or not body[-1]):
        return
    body.append(stripped)


def extract_sections_markdown(
    text: str, *, max_heading_level: int = 4
) -> tuple[HtmlSection, ...]:
    """Parse Markdown ``text`` into heading-anchored :class:`HtmlSection`.

    ATX (``#``..``######``) and setext (``===``/``---`` underline) headings up
    to ``max_heading_level`` start new sections; deeper headings stay as body
    lines. A ``---`` after a blank line is a horizontal rule, not a heading.
    YAML frontmatter (closed by ``---`` or ``...``) is dropped — an
    unterminated opening ``---`` is treated as ordinary content, not
    frontmatter. Newlines are normalized (CRLF/CR to LF), fenced code blocks
    are kept verbatim, and text before the first heading becomes a level-0
    section. Anchors follow an
    approximation of GitHub's slug algorithm: lowercase, keep only Unicode
    word chars/spaces/hyphens (CJK survives), spaces become hyphens, and
    duplicate slugs get ``-1``, ``-2`` suffixes.
    """
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    n = len(lines)
    sections = [_RawSection(heading_level=0, heading_text="", anchor_id="")]
    slug_counts: dict[str, int] = {}
    used_anchors: set[str] = set()

    i = 0
    if lines and lines[0].rstrip() == "---":
        # Frontmatter must be terminated ("---", or YAML's "..." end-of-doc
        # marker); otherwise the opening line is a horizontal rule / content,
        # not frontmatter, and nothing is consumed.
        end = 1
        while end < n and lines[end].rstrip() not in ("---", "..."):
            end += 1
        if end < n:
            i = end + 1

    fence_marker: str | None = None
    while i < n:
        line = lines[i]
        if fence_marker is not None:
            sections[-1].body.append(line)
            if line.startswith(fence_marker):
                fence_marker = None
            i += 1
            continue
        if line.startswith("```") or line.startswith("~~~"):
            fence_marker = line[:3]
            sections[-1].body.append(line)
            i += 1
            continue
        atx = _ATX_HEADING.match(line)
        if atx:
            level = len(atx.group(1))
            if level <= max_heading_level:
                heading = _atx_heading_text(atx.group(2))
                anchor = _anchor(heading, slug_counts, used_anchors)
                sections.append(_RawSection(level, heading, anchor))
            else:
                _append_body(sections[-1].body, line)
            i += 1
            continue
        # Setext: underline-only lines cannot themselves be heading text, so a
        # dash rule after a blank line falls through to the body branch below.
        if line.strip() and _setext_level(line) is None and i + 1 < n:
            level_or_none = _setext_level(lines[i + 1])
            if level_or_none is not None and level_or_none <= max_heading_level:
                heading = line.strip()
                anchor = _anchor(heading, slug_counts, used_anchors)
                sections.append(_RawSection(level_or_none, heading, anchor))
                i += 2
                continue
        _append_body(sections[-1].body, line)
        i += 1

    result: list[HtmlSection] = []
    for raw in sections:
        body = raw.body
        while body and not body[-1]:
            body.pop()
        section_text = "\n".join(body)
        if not raw.heading_text and not section_text:
            continue
        result.append(
            HtmlSection(
                heading_level=raw.heading_level,
                heading_text=raw.heading_text,
                anchor_id=raw.anchor_id,
                text=section_text,
            )
        )
    return tuple(result)
