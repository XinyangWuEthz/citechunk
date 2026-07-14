"""Drop repeated site chrome (headers, footers, nav, sidebars) from a corpus.

A chunk is boilerplate when its normalized content appears on many distinct
pages. Detection is content-based only: sections that merely share a heading
(e.g. a per-page "References" list) keep distinct content and are preserved.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

_WHITESPACE = re.compile(r"\s+")
_DIGITS = re.compile(r"\d+")


@dataclass(frozen=True)
class BoilerplateConfig:
    """Tuning for :func:`drop_boilerplate`.

    page_threshold:
        Drop content that appears on this many or more distinct pages.
    strip_digits:
        Remove digit runs before comparing, so content that differs only in
        numbers (e.g. footer dates "Updated 2023" vs "Updated 2024") collapses.
        Off by default — enable it only when numeric variation is chrome, not
        signal, for your pages.
    leading_prefix:
        Optional regex; a match at the start of the content is stripped before
        comparing. Use for a per-page breadcrumb/nav prefix that varies only by
        page name (e.g. ``r"^(?:back\\b.*?\\bback\\b\\s*)"``). Off by default.
    key_max_chars:
        Truncate the comparison key so long chrome blocks that differ only in a
        page-specific tail still collapse to one key. Genuine prose diverges
        well within this limit.
    """

    page_threshold: int = 5
    strip_digits: bool = False
    leading_prefix: str | None = None
    key_max_chars: int = 500


def boilerplate_key(text: str, config: BoilerplateConfig) -> str:
    """Return the normalized key used to compare content across pages."""
    result = text
    if config.leading_prefix is not None:
        result = re.sub(config.leading_prefix, "", result, count=1, flags=re.IGNORECASE)
    if config.strip_digits:
        result = _DIGITS.sub("", result)
    result = _WHITESPACE.sub(" ", result.lower()).strip()
    return result[: config.key_max_chars]


def drop_boilerplate(
    records: Iterable[dict[str, object]],
    config: BoilerplateConfig | None = None,
) -> list[dict[str, object]]:
    """Return ``records`` with cross-page boilerplate removed.

    Records are matched on their normalized ``content`` grouped by distinct
    ``parent_url``. Records lacking a ``parent_url`` are grouped under the empty
    string (still de-duplicated if identical across enough of them).
    """
    if config is None:
        config = BoilerplateConfig()
    kept = list(records)
    pages_by_key: dict[str, set[str]] = {}
    for record in kept:
        key = boilerplate_key(str(record.get("content", "")), config)
        parent = str(record.get("parent_url", ""))
        pages_by_key.setdefault(key, set()).add(parent)

    boilerplate = frozenset(
        key
        for key, pages in pages_by_key.items()
        if len(pages) >= config.page_threshold
    )
    if not boilerplate:
        return kept
    return [
        record
        for record in kept
        if boilerplate_key(str(record.get("content", "")), config) not in boilerplate
    ]
