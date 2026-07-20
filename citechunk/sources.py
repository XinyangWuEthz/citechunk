"""Declarative source configuration and its TOML loader.

A :class:`Source` describes one site to ingest: where to find its pages, how to
chunk them, how to detect boilerplate, and any extra metadata to stamp onto
every record.
"""

from __future__ import annotations

import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import cast

from .boilerplate import BoilerplateConfig


@dataclass(frozen=True)
class Source:
    title: str
    base_url: str
    id_prefix: str = ""
    sitemap_url: str | None = None
    urls: tuple[str, ...] = ()
    link_container_id: str | None = None
    max_chunk_chars: int = 3200
    min_chunk_chars: int = 40
    overlap: int = 0
    short_policy: str = "merge"
    delay: float = 0.0
    retries: int = 2
    respect_robots: bool = True
    cache_dir: str | None = None
    boilerplate_page_threshold: int = 5
    boilerplate_strip_digits: bool = False
    boilerplate_leading_prefix: str | None = None
    boilerplate_key_max_chars: int = 500
    metadata: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.retries < 0:
            raise ValueError("'retries' must be >= 0")
        if self.delay < 0:
            raise ValueError("'delay' must be >= 0")
        if self.max_chunk_chars <= 0:
            raise ValueError("'max_chunk_chars' must be > 0")
        if self.min_chunk_chars < 0:
            raise ValueError("'min_chunk_chars' must be >= 0")
        if self.min_chunk_chars > self.max_chunk_chars:
            raise ValueError("'min_chunk_chars' must be <= 'max_chunk_chars'")
        if not 0 <= self.overlap < self.max_chunk_chars:
            raise ValueError("'overlap' must be >= 0 and < 'max_chunk_chars'")

    def boilerplate_config(self) -> BoilerplateConfig:
        return BoilerplateConfig(
            page_threshold=self.boilerplate_page_threshold,
            strip_digits=self.boilerplate_strip_digits,
            leading_prefix=self.boilerplate_leading_prefix,
            key_max_chars=self.boilerplate_key_max_chars,
        )


def load_sources(path: Path) -> tuple[Source, ...]:
    """Load ``[[source]]`` entries from a TOML file into :class:`Source`s."""
    data = cast(Mapping[str, object], tomllib.loads(path.read_text(encoding="utf-8")))
    raw = data.get("source")
    if not isinstance(raw, list):
        raise ValueError(f"{path}: no [[source]] entries found")
    entries = cast("list[object]", raw)
    return tuple(_source_from_mapping(entry, path) for entry in entries)


def _source_from_mapping(value: object, path: Path) -> Source:
    if not isinstance(value, dict):
        raise ValueError(f"{path}: each [[source]] must be a table")
    entry = cast(Mapping[str, object], value)
    try:
        return _build_source(entry, path)
    except ValueError as error:
        if str(error).startswith(str(path)):
            raise
        raise ValueError(f"{path}: {error}") from error


def _build_source(entry: Mapping[str, object], path: Path) -> Source:
    return Source(
        title=_req_str(entry, "title", path),
        base_url=_req_str(entry, "base_url", path),
        id_prefix=_opt_str(entry, "id_prefix", ""),
        sitemap_url=_opt_str_or_none(entry, "sitemap_url"),
        urls=_opt_str_tuple(entry, "urls", path),
        link_container_id=_opt_str_or_none(entry, "link_container_id"),
        max_chunk_chars=_opt_int(entry, "max_chunk_chars", 3200, path),
        min_chunk_chars=_opt_int(entry, "min_chunk_chars", 40, path),
        overlap=_opt_int(entry, "overlap", 0, path),
        short_policy=_opt_choice(
            entry, "short_policy", "merge", ("merge", "drop", "keep"), path
        ),
        delay=_opt_float(entry, "delay", 0.0, path),
        retries=_opt_int(entry, "retries", 2, path),
        respect_robots=_opt_bool(entry, "respect_robots", True),
        cache_dir=_opt_str_or_none(entry, "cache_dir"),
        boilerplate_page_threshold=_opt_int(
            entry, "boilerplate_page_threshold", 5, path
        ),
        boilerplate_strip_digits=_opt_bool(entry, "boilerplate_strip_digits", False),
        boilerplate_leading_prefix=_opt_str_or_none(
            entry, "boilerplate_leading_prefix"
        ),
        boilerplate_key_max_chars=_opt_int(
            entry, "boilerplate_key_max_chars", 500, path
        ),
        metadata=_opt_mapping(entry, "metadata"),
    )


def _req_str(entry: Mapping[str, object], key: str, path: Path) -> str:
    value = entry.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{path}: [[source]] missing required string '{key}'")
    return value


def _opt_str(entry: Mapping[str, object], key: str, default: str) -> str:
    value = entry.get(key)
    return value if isinstance(value, str) else default


def _opt_str_or_none(entry: Mapping[str, object], key: str) -> str | None:
    value = entry.get(key)
    return value if isinstance(value, str) and value.strip() else None


def _opt_str_tuple(
    entry: Mapping[str, object], key: str, path: Path
) -> tuple[str, ...]:
    value = entry.get(key)
    if value is None:
        return ()
    if not isinstance(value, list):
        raise ValueError(f"{path}: '{key}' must be a list of strings")
    items = cast("list[object]", value)
    result: list[str] = []
    for item in items:
        if not isinstance(item, str):
            raise ValueError(f"{path}: '{key}' must contain only strings")
        result.append(item)
    return tuple(result)


def _opt_int(entry: Mapping[str, object], key: str, default: int, path: Path) -> int:
    value = entry.get(key)
    if value is None:
        return default
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(f"{path}: '{key}' must be an integer")
    return value


def _opt_float(
    entry: Mapping[str, object], key: str, default: float, path: Path
) -> float:
    value = entry.get(key)
    if value is None:
        return default
    if not isinstance(value, int | float) or isinstance(value, bool):
        raise ValueError(f"{path}: '{key}' must be a number")
    return float(value)


def _opt_choice(
    entry: Mapping[str, object],
    key: str,
    default: str,
    choices: tuple[str, ...],
    path: Path,
) -> str:
    value = entry.get(key)
    if value is None:
        return default
    if not isinstance(value, str) or value not in choices:
        raise ValueError(f"{path}: '{key}' must be one of {', '.join(choices)}")
    return value


def _opt_bool(entry: Mapping[str, object], key: str, default: bool) -> bool:
    value = entry.get(key)
    return value if isinstance(value, bool) else default


def _opt_mapping(entry: Mapping[str, object], key: str) -> Mapping[str, object]:
    value = entry.get(key)
    if isinstance(value, dict):
        return cast(Mapping[str, object], value)
    return {}
