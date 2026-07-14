"""Split HTML into heading-anchored, sanitized text sections.

Uses only the standard library ``html.parser``. Scripts, styles, and comments
are dropped; text is HTML-unescaped, NFKC-normalized, and whitespace-collapsed.
Each ``<h1>``..``<h4>`` starts a new section; text before the first heading
becomes a level-0 section.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from html import unescape
from html.parser import HTMLParser

_HEADING_TAGS = {"h1": 1, "h2": 2, "h3": 3, "h4": 4}
_SKIP_TAGS = {"script", "style"}


@dataclass(frozen=True)
class HtmlSection:
    """A single heading-delimited slice of a page."""

    heading_level: int
    heading_text: str
    anchor_id: str
    text: str


@dataclass
class _RawSection:
    heading_level: int
    anchor_id: str
    heading_parts: list[str] = field(default_factory=list)
    body_parts: list[str] = field(default_factory=list)


class _SectionParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._sections: list[_RawSection] = [_RawSection(heading_level=0, anchor_id="")]
        self._skip_depth = 0
        self._in_heading = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _SKIP_TAGS:
            self._skip_depth += 1
            return
        if tag in _HEADING_TAGS:
            anchor = ""
            for name, value in attrs:
                if name == "id" and value is not None:
                    anchor = value
            self._sections.append(
                _RawSection(heading_level=_HEADING_TAGS[tag], anchor_id=anchor)
            )
            self._in_heading = True

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1
            return
        if tag in _HEADING_TAGS:
            self._in_heading = False

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        current = self._sections[-1]
        if self._in_heading:
            current.heading_parts.append(data)
        else:
            current.body_parts.append(data)

    def sections(self) -> tuple[HtmlSection, ...]:
        result: list[HtmlSection] = []
        for raw in self._sections:
            heading = _normalize("".join(raw.heading_parts))
            body = _normalize("".join(raw.body_parts))
            if not heading and not body:
                continue
            result.append(
                HtmlSection(
                    heading_level=raw.heading_level,
                    heading_text=heading,
                    anchor_id=raw.anchor_id,
                    text=body,
                )
            )
        return tuple(result)


def _normalize(text: str) -> str:
    unescaped = unescape(text)
    normalized = unicodedata.normalize("NFKC", unescaped)
    return " ".join(normalized.split())


def extract_sections(html: str) -> tuple[HtmlSection, ...]:
    """Parse ``html`` into a tuple of heading-anchored :class:`HtmlSection`."""
    parser = _SectionParser()
    parser.feed(html)
    parser.close()
    return parser.sections()
