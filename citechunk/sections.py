"""Split HTML into heading-anchored, structure-preserving text sections.

Uses only the standard library ``html.parser``. Scripts, styles, ``<title>``,
and comments are dropped; text is NFKC-normalized. Block elements produce newline
boundaries, lists render as ``- item`` lines, tables as ``A | B`` rows, and
``<pre>`` blocks are preserved verbatim inside triple-backtick fences. Each
``<h1>``..``<h4>`` (configurable via ``max_heading_level``) starts a new
section; text before the first heading becomes a level-0 section.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from html.parser import HTMLParser

_ALL_HEADINGS = {"h1": 1, "h2": 2, "h3": 3, "h4": 4, "h5": 5, "h6": 6}
_SKIP_TAGS = {"script", "style", "title"}
# Void elements can neither enclose a heading nor be left open, so they never
# donate (or clear) a pending anchor id.
_VOID_TAGS = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
}
# End tags that flush a newline boundary into the body text.
_BLOCK_TAGS = {
    "p",
    "div",
    "section",
    "article",
    "blockquote",
    "ul",
    "ol",
    "table",
    "figure",
    "main",
    "aside",
    "header",
    "footer",
    "nav",
    "tr",
    "li",
    "dt",
    "dd",
}

# A body segment is a mutable ["text", value] or ["verbatim", value] pair.
_Segment = list[str]

_MULTI_NEWLINE = re.compile(r"\n{3,}")


@dataclass(frozen=True)
class HtmlSection:
    """A single heading-delimited slice of a page.

    ``text`` is newline-structured (block boundaries preserved, lists and
    tables rendered as text) and may contain triple-backtick fenced code
    blocks extracted from ``<pre>`` elements.
    """

    heading_level: int
    heading_text: str
    anchor_id: str
    text: str


@dataclass
class _RawSection:
    heading_level: int
    anchor_id: str
    anchor_source: str = ""
    heading_parts: list[str] = field(default_factory=list)
    body: list[_Segment] = field(default_factory=list)


class _SectionParser(HTMLParser):
    def __init__(self, max_heading_level: int) -> None:
        super().__init__(convert_charrefs=True)
        self._max_heading_level = max_heading_level
        self._sections: list[_RawSection] = [
            _RawSection(heading_level=0, anchor_id="")
        ]
        self._skip_depth = 0
        self._in_heading = False
        self._pre_depth = 0
        self._pre_buf = ""
        self._pending_id = ""
        self._pending_tag = ""
        self._row_cells = 0

    # -- helpers ---------------------------------------------------------

    def _cur(self) -> _RawSection:
        return self._sections[-1]

    def _emit_text(self, data: str) -> None:
        body = self._cur().body
        if not body or body[-1][0] != "text":
            body.append(["text", ""])
        body[-1][1] += data

    # -- parser callbacks ------------------------------------------------

    def handle_startendtag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        # A self-closed <script/>/<style/>/<title/> has no content to skip;
        # it must not open a skip scope (there is no matching end tag).
        if tag in _SKIP_TAGS:
            return
        # Route other self-closing tags through handle_starttag so <br/> and
        # <hr/> produce boundaries just like their unclosed counterparts.
        self.handle_starttag(tag, attrs)
        if self._pending_tag == tag:
            # A self-closing element cannot enclose a heading, so its id
            # must not become the next heading's anchor.
            self._pending_id = ""
            self._pending_tag = ""

    def handle_starttag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        if tag in _SKIP_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth > 0:
            return
        if self._in_heading and self._pre_depth == 0 and (
            tag == "pre" or tag in _BLOCK_TAGS
        ):
            # Browsers implicitly close an open heading when a block element
            # starts; mirror that so a missing </h2> does not swallow the body.
            self._in_heading = False
        if tag == "pre":
            self._pre_depth += 1
            if self._pre_depth == 1:
                self._pre_buf = ""
            return
        if self._pre_depth > 0:
            return

        if tag in ("br", "hr"):
            self._emit_text("\n")
            return

        if tag in _ALL_HEADINGS:
            level = _ALL_HEADINGS[tag]
            if level <= self._max_heading_level:
                anchor = ""
                for name, value in attrs:
                    if name == "id" and value:
                        anchor = value
                if anchor:
                    source = "self"
                else:
                    anchor = self._pending_id
                    source = "pending"
                self._sections.append(
                    _RawSection(
                        heading_level=level,
                        anchor_id=anchor,
                        anchor_source=source,
                    )
                )
                self._in_heading = True
                self._pending_id = ""
                self._pending_tag = ""
            else:
                self._emit_text("\n")
            return

        # Priority (b): an <a> id/name inside the heading element.
        if self._in_heading and tag == "a":
            cur = self._cur()
            if cur.anchor_source not in ("self", "a"):
                aid = ""
                for name, value in attrs:
                    if name in ("id", "name") and value:
                        aid = value
                        break
                if aid:
                    cur.anchor_id = aid
                    cur.anchor_source = "a"
            return

        if self._in_heading:
            return

        # Priority (c): remember the most recent non-heading container id.
        # Void elements cannot contain a heading, so they leave it untouched.
        if tag not in _VOID_TAGS:
            newid = ""
            for name, value in attrs:
                if name == "id" and value:
                    newid = value
            self._pending_id = newid
            self._pending_tag = tag if newid else ""

        if tag == "li":
            self._emit_text("\n- ")
        elif tag == "tr":
            self._emit_text("\n")
            self._row_cells = 0
        elif tag in ("td", "th"):
            if self._row_cells > 0:
                self._emit_text(" | ")
            self._row_cells += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIP_TAGS:
            if self._skip_depth > 0:
                self._skip_depth -= 1
            return
        if self._skip_depth > 0:
            return
        if tag == "pre":
            if self._pre_depth > 0:
                self._pre_depth -= 1
                if self._pre_depth == 0:
                    self._cur().body.append(["verbatim", self._pre_buf])
            return
        if self._pre_depth > 0:
            return

        if tag in _ALL_HEADINGS:
            level = _ALL_HEADINGS[tag]
            if level <= self._max_heading_level:
                self._in_heading = False
            else:
                self._emit_text("\n")
            return

        if self._pending_id and tag == self._pending_tag:
            # The element that donated the pending id closed without a heading
            # inside it: the id would anchor an unrelated later heading.
            self._pending_id = ""
            self._pending_tag = ""

        if tag in _BLOCK_TAGS:
            self._emit_text("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        if self._pre_depth > 0:
            self._pre_buf += data
            return
        if self._in_heading:
            self._cur().heading_parts.append(data)
            return
        self._emit_text(data)
        if data.strip():
            self._pending_id = ""
            self._pending_tag = ""

    # -- output ----------------------------------------------------------

    def sections(self) -> tuple[HtmlSection, ...]:
        if self._pre_depth > 0 and self._pre_buf.strip():
            # Unclosed <pre> (malformed or truncated markup): flush the buffer
            # so everything captured after it is not silently dropped.
            self._cur().body.append(["verbatim", self._pre_buf])
            self._pre_depth = 0
            self._pre_buf = ""
        result: list[HtmlSection] = []
        for raw in self._sections:
            heading = _normalize_heading("".join(raw.heading_parts))
            body = _assemble_body(raw.body)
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


def _normalize_heading(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text)
    return " ".join(normalized.split())


def _normalize_body_text(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text)
    normalized = normalized.replace("\t", " ")
    lines = [" ".join(line.split()) for line in normalized.split("\n")]
    joined = "\n".join(lines)
    joined = _MULTI_NEWLINE.sub("\n\n", joined)
    return joined.strip("\n")


def _fence(code: str) -> str:
    lines = code.split("\n")
    while lines and lines[0].strip() == "":
        lines.pop(0)
    while lines and lines[-1].strip() == "":
        lines.pop()
    return "```\n" + "\n".join(lines) + "\n```"


def _assemble_body(segments: list[_Segment]) -> str:
    pieces: list[str] = []
    for kind, value in segments:
        if kind == "text":
            norm = _normalize_body_text(value)
            if norm:
                pieces.append(norm)
        else:
            pieces.append(_fence(value))
    return "\n\n".join(pieces).strip()


def extract_sections(
    html: str, *, max_heading_level: int = 4
) -> tuple[HtmlSection, ...]:
    """Parse ``html`` into a tuple of heading-anchored :class:`HtmlSection`.

    Headings up to ``max_heading_level`` (default 4) start new sections;
    deeper headings are folded into the body text.
    """
    parser = _SectionParser(max_heading_level)
    parser.feed(html)
    parser.close()
    return parser.sections()
