"""``citechunk`` command-line interface."""

from __future__ import annotations

import argparse
import logging
from collections.abc import Sequence
from pathlib import Path

from .chunker import slugify
from .fetch import DEFAULT_TIMEOUT, DEFAULT_USER_AGENT, FetchedPage, page_title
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
    ingest.add_argument("--id-prefix", default="", help="prefix for chunk ids")
    ingest.add_argument("--sitemap-url", help="a page whose links list the content")
    ingest.add_argument(
        "--urls", nargs="*", default=[], help="explicit page URLs to ingest"
    )
    ingest.add_argument(
        "--html-dir",
        type=Path,
        help="ingest local *.html files instead of fetching (offline)",
    )
    ingest.add_argument(
        "--link-container-id",
        help="only follow sitemap links inside the element with this id",
    )
    ingest.add_argument("--max-chunk-chars", type=int, default=3200)
    ingest.add_argument("--min-chunk-chars", type=int, default=40)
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
    return 2


def _run_ingest(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    if args.config is not None:
        sources = load_sources(args.config)
        out_dir = args.out_dir or Path("citechunk-out")
        for source in sources:
            records = ingest_source(
                source, timeout=args.timeout, user_agent=args.user_agent
            )
            name = (
                source.id_prefix.rstrip("-") or slugify(source.title) or "source"
            ) + ".json"
            write_corpus(records, out_dir / name)
            print(f"{source.title}: {len(records)} records -> {out_dir / name}")
        return 0

    if not args.title or not args.base_url:
        parser.error("ad-hoc mode requires --title and --base-url (or use --config)")

    source = Source(
        title=args.title,
        base_url=args.base_url,
        id_prefix=args.id_prefix,
        sitemap_url=args.sitemap_url,
        urls=tuple(args.urls),
        link_container_id=args.link_container_id,
        max_chunk_chars=args.max_chunk_chars,
        min_chunk_chars=args.min_chunk_chars,
    )
    if args.html_dir is not None:
        records = build_records(_pages_from_dir(args.html_dir, source.base_url), source)
    else:
        records = ingest_source(
            source, timeout=args.timeout, user_agent=args.user_agent
        )
    out = args.out or Path("corpus.json")
    write_corpus(records, out)
    print(f"{len(records)} records -> {out}")
    return 0


def _pages_from_dir(directory: Path, base_url: str) -> tuple[FetchedPage, ...]:
    pages: list[FetchedPage] = []
    for path in sorted(directory.glob("*.html")):
        html = path.read_text(encoding="utf-8", errors="replace")
        url = base_url.rstrip("/") + "/" + path.name
        pages.append(FetchedPage(url=url, title=page_title(html, path.stem), html=html))
    return tuple(pages)
