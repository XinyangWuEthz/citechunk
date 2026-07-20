"""Benchmark citechunk against fixed-window chunking on offline fixtures.

Run from the repository root:

    .venv/bin/python benchmarks/run.py

Two systems are compared over the same 8 fixture pages (a fictional
Sphinx/Docusaurus-style docs site for the "photonlab" SDK):

* citechunk — ``extract_sections`` + ``chunk_page`` (default sizing) +
  ``drop_boilerplate`` via the public API.
* fixed-window — the same extracted plain text (headings + section texts
  joined), split into 3200-char windows with 200-char overlap, breaking at
  the nearest whitespace. Window URLs are the bare page URL (no fragment),
  which is the honest behavior of a fixed-window chunker.

Everything is stdlib-only and fully deterministic: no network, no
randomness. The queries below were written together with the fixtures,
before either system was ever scored on them.
"""

from __future__ import annotations

import html as html_module
import math
import re
import time
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path

from citechunk import chunk_page, chunk_to_record, drop_boilerplate, extract_sections
from citechunk import page_title as derive_page_title

FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures"
BASE_URL = "https://docs.photonlab.example"
SOURCE_TITLE = "PhotonLab SDK"

# Deterministic page order.
PAGES = [
    "index",
    "installation",
    "api-reference",
    "configuration",
    "tutorial",
    "zh-guide",
    "theory",
    "sphinx-api",
]

WINDOW_CHARS = 3200
WINDOW_OVERLAP = 200

# Shared chrome markers repeated on every fixture page (nav / footer).
BOILERPLATE_MARKERS = ("Docs Home", "Built with DocForge")

# (query, page stem, must-contain snippet). Written BEFORE scoring, two per
# fixture page, including two Chinese queries. A retrieved chunk is a hit
# iff its content contains the snippet verbatim.
QUERIES: list[tuple[str, str, str]] = [
    (
        "how do I install photonlab with pip",
        "installation",
        "pip install photonlab",
    ),
    (
        "install photonlab from source in editable mode",
        "installation",
        "clone the repository and install it in editable",
    ),
    (
        "what does the photonlab sdk wrap vendor protocols",
        "index",
        "wraps vendor serial protocols behind one typed Python API",
    ),
    (
        "which spectrometer hardware models are supported",
        "index",
        "ships drivers for the SpectraCore 400 and",
    ),
    (
        "laser set_power parameter range milliwatts",
        "api-reference",
        "a float in milliwatts between 0.0 and 500.0",
    ),
    (
        "detector read default timeout seconds",
        "api-reference",
        "the default timeout is 5.0 seconds",
    ),
    (
        "PHOTONLAB_CACHE_DIR firmware cache directory",
        "configuration",
        "the directory where downloaded firmware images are",
    ),
    (
        "photonlab.toml sample_rate acquisition hertz",
        "configuration",
        "sample_rate key sets the acquisition sample rate in hertz",
    ),
    (
        "acquire a single trace from the detector",
        "tutorial",
        "record a single trace from the detector",
    ),
    (
        "plot the trace with matplotlib",
        "tutorial",
        "Pass the trace samples to matplotlib",
    ),
    (
        "如何校准激光器的输出功率",
        "zh-guide",
        "校准激光器的输出功率",
    ),
    (
        "如何设置采样率",
        "zh-guide",
        "采样率可以在配置文件中通过 sample_rate 键设置",
    ),
    (
        "shot noise square root optical power",
        "theory",
        "the noise amplitude grows with the square",
    ),
    (
        "which noise models does the pipeline support",
        "theory",
        "three noise models: thermal, shot, and flicker",
    ),
    (
        "read_hdf5 load trace archive",
        "sphinx-api",
        "loads a trace archive produced by the HDF5 writer",
    ),
    (
        "write_results stream results to disk",
        "sphinx-api",
        "streams measurement results to disk",
    ),
]


# -- corpus construction ------------------------------------------------------


def load_pages() -> list[dict[str, str]]:
    pages = []
    for stem in PAGES:
        html = (FIXTURE_DIR / f"{stem}.html").read_text(encoding="utf-8")
        url = f"{BASE_URL}/{stem}"
        pages.append(
            {
                "stem": stem,
                "url": url,
                "html": html,
                "title": derive_page_title(html, url),
            }
        )
    return pages


def build_citechunk_records(pages: list[dict[str, str]]) -> list[dict[str, object]]:
    records: list[dict[str, object]] = []
    for page in pages:
        sections = extract_sections(page["html"])
        chunks = chunk_page(
            sections,
            page_url=page["url"],
            page_title=page["title"],
            source_title=SOURCE_TITLE,
        )
        records.extend(chunk_to_record(chunk) for chunk in chunks)
    return drop_boilerplate(records)


def page_plain_text(html: str) -> str:
    """The page text as citechunk sees it: headings + section bodies joined."""
    blocks: list[str] = []
    for section in extract_sections(html):
        if section.heading_text:
            blocks.append(section.heading_text)
        if section.text:
            blocks.append(section.text)
    return "\n\n".join(blocks)


def fixed_windows(text: str) -> list[str]:
    """3200-char windows, 200-char overlap, cut back to nearest whitespace."""
    text = text.strip()
    windows: list[str] = []
    start = 0
    n = len(text)
    while start < n:
        end = min(start + WINDOW_CHARS, n)
        if end < n:
            cut = end
            while cut > start and not text[cut - 1].isspace():
                cut -= 1
            if cut > start:
                end = cut
        windows.append(text[start:end].strip())
        if end >= n:
            break
        nxt = end - WINDOW_OVERLAP
        # Start the next window on a word boundary.
        while 0 < nxt < n and not text[nxt - 1].isspace():
            nxt += 1
        start = nxt if nxt > start else end
    return [w for w in windows if w]


def build_baseline_records(pages: list[dict[str, str]]) -> list[dict[str, object]]:
    records: list[dict[str, object]] = []
    for page in pages:
        for i, window in enumerate(fixed_windows(page_plain_text(page["html"]))):
            records.append(
                {
                    "id": f'{page["stem"]}-w{i}',
                    "url": page["url"],  # no fragment: honest baseline
                    "parent_url": page["url"],
                    "breadcrumbs": [],
                    "content": window,
                }
            )
    return records


# -- metric helpers -----------------------------------------------------------


class _IdCollector(HTMLParser):
    """Collect every id= and a-name= attribute value in a document."""

    def __init__(self) -> None:
        super().__init__()
        self.ids: set[str] = set()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for name, value in attrs:
            if name == "id" and value:
                self.ids.add(value)
            if tag == "a" and name == "name" and value:
                self.ids.add(value)

    def handle_startendtag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        self.handle_starttag(tag, attrs)


def collect_ids(html: str) -> set[str]:
    collector = _IdCollector()
    collector.feed(html)
    collector.close()
    return collector.ids


def pct(numerator: int, denominator: int) -> float:
    return 100.0 * numerator / denominator if denominator else 0.0


def anchor_resolvable(
    records: list[dict[str, object]],
    ids_by_url: dict[str, set[str]],
    fragmentless_resolves: bool,
) -> tuple[int, int, list[str]]:
    """Fragments must exist in the source HTML; see README footnote [1]."""
    ok = 0
    unresolved: list[str] = []
    for record in records:
        url = str(record["url"])
        if "#" in url:
            page, fragment = url.split("#", 1)
            if fragment in ids_by_url[page]:
                ok += 1
            else:
                unresolved.append(url)
        elif fragmentless_resolves:
            ok += 1
        else:
            unresolved.append(url)
    return ok, len(records), unresolved


def citation_depth(records: list[dict[str, object]]) -> tuple[int, int]:
    deep = sum(1 for r in records if len(list(r.get("breadcrumbs", []))) >= 3)
    return deep, len(records)


_CJK_RANGES = ((0x3000, 0x303F), (0x3400, 0x4DBF), (0x4E00, 0x9FFF))


def _is_cjk(ch: str) -> bool:
    return any(lo <= ord(ch) <= hi for lo, hi in _CJK_RANGES)


def clean_start(content: str) -> bool:
    """First char is uppercase, CJK, a list/table/code marker, or a digit."""
    stripped = content.lstrip()
    if not stripped:
        return False
    ch = stripped[0]
    return ch.isupper() or ch.isdigit() or ch in "-|`#*" or _is_cjk(ch)


def clean_starts(records: list[dict[str, object]]) -> tuple[int, int]:
    good = sum(1 for r in records if clean_start(str(r["content"])))
    return good, len(records)


_PRE_BLOCK = re.compile(r"<pre[^>]*>(.*?)</pre>", re.DOTALL)


def code_blocks_by_page(pages: list[dict[str, str]]) -> dict[str, list[str]]:
    """Per page URL, the verbatim body of each <pre> block (unescaped,
    leading/trailing blank lines trimmed — the same trim citechunk applies
    when fencing)."""
    blocks: dict[str, list[str]] = {}
    for page in pages:
        page_blocks = []
        for raw in _PRE_BLOCK.findall(page["html"]):
            lines = html_module.unescape(raw).split("\n")
            while lines and not lines[0].strip():
                lines.pop(0)
            while lines and not lines[-1].strip():
                lines.pop()
            if lines:
                page_blocks.append("\n".join(lines))
        blocks[page["url"]] = page_blocks
    return blocks


def intact_code_fences(
    records: list[dict[str, object]],
    blocks_by_page: dict[str, list[str]],
) -> tuple[int, int, list[str]]:
    """A block is intact iff its full verbatim body appears in exactly one
    of the page's chunks and that chunk's ``` fences are balanced."""
    by_page: dict[str, list[str]] = {}
    for record in records:
        by_page.setdefault(str(record["parent_url"]), []).append(
            str(record["content"])
        )
    intact = 0
    total = 0
    broken: list[str] = []
    for page_url, blocks in blocks_by_page.items():
        contents = by_page.get(page_url, [])
        for block in blocks:
            total += 1
            holders = [c for c in contents if block in c]
            if len(holders) == 1 and holders[0].count("```") % 2 == 0:
                intact += 1
            else:
                first_line = block.split("\n", 1)[0]
                broken.append(
                    f"{page_url} :: {first_line[:60]} "
                    f"(in {len(holders)} chunks)"
                )
    return intact, total, broken


def boilerplate_rate(records: list[dict[str, object]]) -> tuple[int, int]:
    dirty = sum(
        1
        for r in records
        if any(marker in str(r["content"]) for marker in BOILERPLATE_MARKERS)
    )
    return dirty, len(records)


# -- BM25 ---------------------------------------------------------------------

_TOKEN = re.compile(r"[a-z0-9_]+|[\u3000-\u303f\u3400-\u4dbf\u4e00-\u9fff]")


def tokenize(text: str) -> list[str]:
    """Lowercase word runs, plus every CJK character as its own token."""
    return _TOKEN.findall(text.lower())


class BM25:
    def __init__(self, docs: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self.tf = [Counter(doc) for doc in docs]
        self.doc_len = [len(doc) for doc in docs]
        self.avgdl = sum(self.doc_len) / len(docs) if docs else 0.0
        df: Counter[str] = Counter()
        for doc in docs:
            df.update(set(doc))
        n = len(docs)
        self.idf = {
            term: math.log(1.0 + (n - count + 0.5) / (count + 0.5))
            for term, count in df.items()
        }

    def scores(self, query: list[str]) -> list[float]:
        out = []
        for tf, dl in zip(self.tf, self.doc_len, strict=True):
            score = 0.0
            norm = self.k1 * (1.0 - self.b + self.b * dl / self.avgdl)
            for term in query:
                freq = tf.get(term, 0)
                if freq:
                    score += (
                        self.idf[term] * freq * (self.k1 + 1.0) / (freq + norm)
                    )
            out.append(score)
        return out


def retrieval_hits(
    records: list[dict[str, object]],
) -> tuple[int, int, list[str], list[str], list[str]]:
    """(hit@1, hit@3, misses@1, misses@3, snippets absent from corpus).

    Each system is indexed on the text it would hand to an embedder:
    citechunk's ``embed_text`` (citation-prefixed content, the documented
    embedding field) and the baseline's window text. Hits are judged on the
    displayed ``content`` in both cases.
    """
    contents = [str(r["content"]) for r in records]
    embed_texts = [str(r.get("embed_text", r["content"])) for r in records]
    bm25 = BM25([tokenize(t) for t in embed_texts])
    hits1 = 0
    hits3 = 0
    misses1: list[str] = []
    misses3: list[str] = []
    absent: list[str] = []
    for query, _stem, snippet in QUERIES:
        if not any(snippet in c for c in contents):
            absent.append(f"{query!r} → {snippet!r}")
        scores = bm25.scores(tokenize(query))
        ranked = sorted(range(len(contents)), key=lambda i: (-scores[i], i))
        top3 = [contents[i] for i in ranked[:3]]
        if snippet in top3[0]:
            hits1 += 1
        else:
            misses1.append(query)
        if any(snippet in c for c in top3):
            hits3 += 1
        else:
            misses3.append(query)
    return hits1, hits3, misses1, misses3, absent


# -- report -------------------------------------------------------------------


def main() -> None:
    started = time.perf_counter()
    pages = load_pages()
    ids_by_url = {page["url"]: collect_ids(page["html"]) for page in pages}
    blocks_by_page = code_blocks_by_page(pages)

    cite = build_citechunk_records(pages)
    base = build_baseline_records(pages)

    c_anchor = anchor_resolvable(cite, ids_by_url, fragmentless_resolves=True)
    b_anchor = anchor_resolvable(base, ids_by_url, fragmentless_resolves=False)
    c_depth, b_depth = citation_depth(cite), citation_depth(base)
    c_clean, b_clean = clean_starts(cite), clean_starts(base)
    c_code = intact_code_fences(cite, blocks_by_page)
    b_code = intact_code_fences(base, blocks_by_page)
    c_boiler, b_boiler = boilerplate_rate(cite), boilerplate_rate(base)
    c_ret = retrieval_hits(cite)
    b_ret = retrieval_hits(base)

    n_queries = len(QUERIES)
    rows = [
        ("chunks", f"{len(cite)}", f"{len(base)}"),
        (
            "anchor_resolvable [1]",
            f"{pct(c_anchor[0], c_anchor[1]):.1f}% ({c_anchor[0]}/{c_anchor[1]})",
            f"{pct(b_anchor[0], b_anchor[1]):.1f}% ({b_anchor[0]}/{b_anchor[1]})",
        ),
        (
            "citation_depth ≥3 [2]",
            f"{pct(*c_depth):.1f}% ({c_depth[0]}/{c_depth[1]})",
            f"{pct(*b_depth):.1f}% ({b_depth[0]}/{b_depth[1]})",
        ),
        (
            "clean_starts [3]",
            f"{pct(*c_clean):.1f}% ({c_clean[0]}/{c_clean[1]})",
            f"{pct(*b_clean):.1f}% ({b_clean[0]}/{b_clean[1]})",
        ),
        (
            "intact_code_fences [4]",
            f"{pct(c_code[0], c_code[1]):.1f}% ({c_code[0]}/{c_code[1]})",
            f"{pct(b_code[0], b_code[1]):.1f}% ({b_code[0]}/{b_code[1]})",
        ),
        (
            "boilerplate_rate [5]",
            f"{pct(*c_boiler):.1f}% ({c_boiler[0]}/{c_boiler[1]})",
            f"{pct(*b_boiler):.1f}% ({b_boiler[0]}/{b_boiler[1]})",
        ),
        (
            "BM25 hit@1 [6]",
            f"{pct(c_ret[0], n_queries):.1f}% ({c_ret[0]}/{n_queries})",
            f"{pct(b_ret[0], n_queries):.1f}% ({b_ret[0]}/{n_queries})",
        ),
        (
            "BM25 hit@3 [6]",
            f"{pct(c_ret[1], n_queries):.1f}% ({c_ret[1]}/{n_queries})",
            f"{pct(b_ret[1], n_queries):.1f}% ({b_ret[1]}/{n_queries})",
        ),
    ]

    widths = [
        max(len(row[i]) for row in [("Metric", "citechunk", "fixed-window"), *rows])
        for i in range(3)
    ]
    header = ("Metric", "citechunk", "fixed-window")
    print(f"| {header[0]:<{widths[0]}} | {header[1]:>{widths[1]}} "
          f"| {header[2]:>{widths[2]}} |")
    print(f"|{'-' * (widths[0] + 2)}|{'-' * (widths[1] + 2)}"
          f"|{'-' * (widths[2] + 2)}|")
    for name, c_val, b_val in rows:
        print(f"| {name:<{widths[0]}} | {c_val:>{widths[1]}} "
              f"| {b_val:>{widths[2]}} |")

    print()
    if c_anchor[2]:
        print("citechunk unresolved anchors (slug-fallback headings, see [1]):")
        for url in c_anchor[2]:
            print(f"  - {url}")
    if c_code[2]:
        print("citechunk broken code blocks:")
        for entry in c_code[2]:
            print(f"  - {entry}")
    if b_code[2]:
        print("fixed-window broken code blocks:")
        for entry in b_code[2]:
            print(f"  - {entry}")
    for label, ret in (("citechunk", c_ret), ("fixed-window", b_ret)):
        if ret[4]:
            print(f"{label}: snippets not present in ANY chunk:")
            for entry in ret[4]:
                print(f"  - {entry}")
        if ret[2]:
            print(f"{label} misses at hit@1: {ret[2]}")
        if ret[3]:
            print(f"{label} misses at hit@3: {ret[3]}")
    print(f"\n{len(pages)} pages, {n_queries} queries, "
          f"{time.perf_counter() - started:.2f}s")


if __name__ == "__main__":
    main()
