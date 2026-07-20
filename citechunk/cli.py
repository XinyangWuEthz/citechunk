"""``citechunk`` command-line interface."""

from __future__ import annotations

import argparse
import logging
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from .chunker import slugify
from .fetch import DEFAULT_TIMEOUT, DEFAULT_USER_AGENT, FetchedPage, page_title
from .markdown import extract_sections_markdown
from .pipeline import build_records, ingest_source, write_corpus
from .sources import Source, load_sources


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="citechunk",
        description="Turn hierarchical HTML into citation-ready chunks for RAG.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    ingest = sub.add_parser("ingest", help="fetch/parse HTML into a JSON chunk corpus")
    ingest.add_argument(
        "--config", type=Path, help="TOML file with one or more [[source]] entries"
    )
    ingest.add_argument("--out", type=Path, help="output JSON file (ad-hoc mode)")
    ingest.add_argument(
        "--out-dir",
        type=Path,
        help="output directory, one file per source (config mode)",
    )
    ingest.add_argument("--title", help="source title / breadcrumb root (ad-hoc)")
    ingest.add_argument("--base-url", help="site base URL (ad-hoc)")
    ingest.add_argument("--id-prefix", help="prefix for chunk ids")
    ingest.add_argument("--sitemap-url", help="a page whose links list the content")
    ingest.add_argument(
        "--urls", nargs="*", default=[], help="explicit page URLs to ingest"
    )
    ingest.add_argument(
        "--html-dir",
        type=Path,
        help="ingest local HTML/Markdown files (*.html, *.htm, *.md) instead of "
        "fetching (offline)",
    )
    ingest.add_argument(
        "--link-container-id",
        help="only follow sitemap links inside the element with this id",
    )
    # Chunking/fetch flags default to None so config mode can tell "the user
    # passed this flag" (override the TOML value) from "left at the default"
    # (keep the TOML value). Effective defaults live on Source.
    ingest.add_argument(
        "--max-chunk-chars", type=int, help="maximum chunk size (default 3200)"
    )
    ingest.add_argument(
        "--min-chunk-chars", type=int, help="minimum chunk size (default 40)"
    )
    ingest.add_argument(
        "--overlap",
        type=int,
        help="overlap between split chunks (chars; default 0)",
    )
    ingest.add_argument(
        "--short-policy",
        choices=["merge", "drop", "keep"],
        help="what to do with sections below --min-chunk-chars (default merge)",
    )
    ingest.add_argument(
        "--delay",
        type=float,
        help="seconds to sleep between consecutive page fetches (default 0)",
    )
    ingest.add_argument(
        "--retries",
        type=int,
        help="retries for transient fetch failures (default 2)",
    )
    ingest.add_argument(
        "--no-robots", action="store_true", help="do not honor robots.txt"
    )
    ingest.add_argument(
        "--cache-dir", type=Path, help="cache fetched HTML in this directory"
    )
    ingest.add_argument(
        "--refresh", action="store_true", help="refetch pages even when cached"
    )
    ingest.add_argument(
        "--jsonl",
        action="store_true",
        help="config mode: write JSON Lines (.jsonl) per source instead of .json",
    )
    ingest.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT)
    ingest.add_argument("--user-agent", default=DEFAULT_USER_AGENT)
    ingest.add_argument("-v", "--verbose", action="store_true")

    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING, format="%(message)s"
    )
    if args.command == "ingest":
        return _run_ingest(args, parser)
    parser.error(f"unknown command {args.command!r}")


def _source_overrides(args: argparse.Namespace) -> dict[str, Any]:
    """Explicitly passed CLI flags, to override TOML source values."""
    overrides: dict[str, Any] = {}
    for name in (
        "id_prefix",
        "max_chunk_chars",
        "min_chunk_chars",
        "overlap",
        "short_policy",
        "delay",
        "retries",
    ):
        value = getattr(args, name)
        if value is not None:
            overrides[name] = value
    if args.no_robots:
        overrides["respect_robots"] = False
    return overrides


def _corpus_name(source: Source, suffix: str) -> str:
    return (source.id_prefix.rstrip("-") or slugify(source.title) or "source") + suffix


def _run_ingest(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    cache_dir = str(args.cache_dir) if args.cache_dir is not None else None

    if args.config is not None:
        out_dir = args.out_dir or Path("citechunk-out")
        suffix = ".jsonl" if args.jsonl else ".json"
        overrides = _source_overrides(args)
        sources = [
            replace(source, **overrides) if overrides else source
            for source in load_sources(args.config)
        ]
        names: dict[str, str] = {}
        for source in sources:
            name = _corpus_name(source, suffix)
            if name in names:
                parser.error(
                    f"sources {names[name]!r} and {source.title!r} would both "
                    f"write {name!r}; give them distinct titles or id_prefix "
                    "values"
                )
            names[name] = source.title
        for source in sources:
            records = ingest_source(
                source,
                timeout=args.timeout,
                user_agent=args.user_agent,
                cache_dir=cache_dir,
                refresh=args.refresh,
            )
            name = _corpus_name(source, suffix)
            write_corpus(records, out_dir / name)
            print(f"{source.title}: {len(records)} records -> {out_dir / name}")
        return 0

    if not args.title or not args.base_url:
        parser.error("ad-hoc mode requires --title and --base-url (or use --config)")

    # Flags left at None fall back to the Source dataclass defaults.
    source = Source(
        title=args.title,
        base_url=args.base_url,
        sitemap_url=args.sitemap_url,
        urls=tuple(args.urls),
        link_container_id=args.link_container_id,
        **_source_overrides(args),
    )
    if args.html_dir is not None:
        records = build_records(_pages_from_dir(args.html_dir, source.base_url), source)
    else:
        records = ingest_source(
            source,
            timeout=args.timeout,
            user_agent=args.user_agent,
            cache_dir=cache_dir,
            refresh=args.refresh,
        )
    out = args.out or Path("corpus.json")
    write_corpus(records, out)
    print(f"{len(records)} records -> {out}")
    return 0


def _markdown_title(text: str, fallback: str) -> str:
    """Return the first level-1 Markdown heading, or ``fallback``."""
    for section in extract_sections_markdown(text):
        if section.heading_level == 1 and section.heading_text:
            return section.heading_text
    return fallback


def _pages_from_dir(directory: Path, base_url: str) -> tuple[FetchedPage, ...]:
    paths = sorted(
        path
        for pattern in ("*.html", "*.htm", "*.md")
        for path in directory.glob(pattern)
    )
    pages: list[FetchedPage] = []
    for path in paths:
        text = path.read_text(encoding="utf-8", errors="replace")
        url = base_url.rstrip("/") + "/" + path.name
        if path.suffix == ".md":
            title = _markdown_title(text, path.stem)
            pages.append(FetchedPage(url=url, title=title, html=text, kind="markdown"))
        else:
            pages.append(
                FetchedPage(url=url, title=page_title(text, path.stem), html=text)
            )
    return tuple(pages)
