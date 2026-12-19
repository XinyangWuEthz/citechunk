# citechunk

[![CI](https://github.com/XinyangWuEthz/citechunk/actions/workflows/ci.yml/badge.svg)](https://github.com/XinyangWuEthz/citechunk/actions/workflows/ci.yml)
[![PyPI version](https://img.shields.io/pypi/v/citechunk.svg)](https://pypi.org/project/citechunk/)
[![Python versions](https://img.shields.io/pypi/pyversions/citechunk.svg)](https://pypi.org/project/citechunk/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

**Turn hierarchical HTML (and Markdown) into citation-ready chunks for retrieval-augmented generation (RAG).**

Most HTML chunkers split on character counts and throw away structure. `citechunk`
splits on the document's own heading hierarchy and keeps the structure that lets an
assistant **cite** a source instead of only answering from it: every chunk carries a
stable id, a resolvable `url#anchor`, a human-readable citation, and a breadcrumb
trail — the web equivalent of "Chapter 3, pp. 42–44" for content that has section
anchors instead of page numbers.

- **Zero runtime dependencies** — standard library only (`html.parser`, `urllib`, `tomllib`).
- **True heading-hierarchy breadcrumbs** — an `<h3>` nests under its `<h2>` ancestor, so a
  chunk cites `Source › Page › Section › Subsection` and deep-links to its own anchor.
- **Block-aware extraction** — fenced code blocks stay verbatim and atomic, tables become
  `A | B` rows, list markers are kept; oversize sections split on sentence/clause boundaries,
  never mid-heading and never mid-fence.
- **Token-aware sizing** — pass a `length_fn` (e.g. a tiktoken encoder) to size chunks in
  tokens instead of characters; optional inter-chunk `overlap`.
- **CJK-aware** — Chinese/Japanese sentence splitting and Unicode-word slugs (`动力学` → `动力学`).
- **`embed_text`** — a citation-prefixed content field (Anthropic *Contextual Retrieval*-style)
  so the embedding vector carries its own provenance.
- **Boilerplate filtering** — drops headers/footers/nav that repeat across pages, while
  keeping genuinely distinct sections that merely share a heading.
- **Batteries for fetching** — real `sitemap.xml` + sitemap-index support, `robots.txt`
  respect, retries with backoff, per-request delay, and a local HTML cache for incremental
  re-ingestion. Markdown ingestion, JSON and JSONL output, and LangChain/LlamaIndex adapters.

## Install

`citechunk` is on [PyPI](https://pypi.org/project/citechunk/) and needs Python 3.11 or newer.

```bash
pip install citechunk                 # core: zero runtime dependencies
pip install 'citechunk[langchain]'    # + LangChain adapter deps
pip install 'citechunk[llamaindex]'   # + LlamaIndex adapter deps
```

With [uv](https://docs.astral.sh/uv/): `uv add citechunk` (or `uv pip install citechunk`).

From a clone, for development:

```bash
pip install -e ".[dev]"
```

## Quickstart (library)

```python
from citechunk import extract_sections, chunk_page, chunk_to_record

html = """
<h1 id="kinetics">Kinetics</h1>
<p>Binding is described by association and dissociation rate constants.</p>
<h2 id="one-to-one">The 1:1 interaction model</h2>
<p>k_obs = k_on * C + k_off describes the observed rate for a 1:1 interaction.</p>
"""

sections = extract_sections(html)
chunks = chunk_page(
    sections,
    page_url="https://example.com/kinetics",
    page_title="Kinetics",
    source_title="Example Docs",
    id_prefix="docs-",
)

for chunk in chunks:
    print("id:", chunk.id)
    print("url:", chunk.url)
    print("citation:", chunk.citation)
    print("breadcrumbs:", chunk.breadcrumbs)
    print("---")

record = chunk_to_record(chunks[-1], metadata={"source_type": "external_reference"})
```

Real output:

```text
id: docs-kinetics-kinetics
url: https://example.com/kinetics#kinetics
citation: Example Docs › Kinetics (example.com)
breadcrumbs: ('Example Docs', 'Kinetics')
---
id: docs-kinetics-one-to-one
url: https://example.com/kinetics#one-to-one
citation: Example Docs › Kinetics › The 1:1 interaction model (example.com)
breadcrumbs: ('Example Docs', 'Kinetics', 'The 1:1 interaction model')
---
```

A retrieved chunk then lets your LLM answer *and* attribute:

> In a 1:1 interaction model the analyte binds a single ligand site, so the
> sensorgram follows a single exponential with observed rate k_obs = k_on·C + k_off.
>
> Source: Example Docs › Kinetics › The 1:1 interaction model (example.com)

### Nested headings → real breadcrumbs

The headline feature: an `<h3>`'s breadcrumb includes its `<h2>` ancestor, tracked by
the true heading hierarchy (not indentation).

```python
from citechunk import extract_sections, chunk_page

html = """
<h1 id="guide">Sampling Guide</h1>
<p>How to configure acquisition on the PhotonLab instrument.</p>
<h2 id="acquisition">Acquisition</h2>
<p>The acquisition subsystem controls how samples are captured over time.</p>
<h3 id="sampling-rate">Sampling rate</h3>
<p>Set the sampling rate to at least twice the highest frequency of interest.</p>
"""
sections = extract_sections(html)
chunks = chunk_page(
    sections,
    page_url="https://docs.photonlab.example/guide",
    page_title="Sampling Guide",
    source_title="PhotonLab SDK",
    id_prefix="pl-",
)
sub = next(c for c in chunks if c.title == "Sampling rate")
print(sub.id)
print(sub.url)
print(sub.breadcrumbs)
print(sub.citation)
```

Real output — the h3 chunk carries its full ancestry:

```text
pl-sampling-guide-sampling-rate
https://docs.photonlab.example/guide#sampling-rate
('PhotonLab SDK', 'Sampling Guide', 'Acquisition', 'Sampling rate')
PhotonLab SDK › Sampling Guide › Acquisition › Sampling rate (docs.photonlab.example)
```

### Token-aware sizing

Pass a `length_fn` and `max_chunk_chars`/`min_chunk_chars`/`overlap` are all measured in
that function's units. With a tiktoken encoder you get token-bounded chunks:

```python
import tiktoken
enc = tiktoken.get_encoding("cl100k_base")
chunks = chunk_page(sections, page_url=url, page_title=title,
                    length_fn=lambda s: len(enc.encode(s)), max_chunk_chars=512)
```

Any `str -> int` callable works — here a word-count function caps chunks at 50 words:

```python
from citechunk import extract_sections, chunk_page

html = "<h1 id='a'>A</h1><p>" + " ".join(f"word{i}" for i in range(200)) + "</p>"
sections = extract_sections(html)
chunks = chunk_page(sections, page_url="https://e.com/a", page_title="A",
                    length_fn=lambda s: len(s.split()),
                    max_chunk_chars=50, min_chunk_chars=5)
print(len(chunks), [len(c.content.split()) for c in chunks])
# 6 [28, 27, 28, 26, 48, 47]
```

## End-to-end RAG demo

[`examples/rag_quickstart.py`](examples/rag_quickstart.py) ingests the benchmark fixtures
offline, builds a tiny stdlib BM25 index over each chunk's `embed_text` (or a
`sentence_transformers` dense retriever if it happens to be installed — a guarded, optional
swap), and answers two questions (one English, one Chinese) by retrieving the top 3 chunks:

```bash
.venv/bin/python examples/rag_quickstart.py
```

Trimmed real output — note the grounding content *and* the deep link the model can cite:

````text
Ingested 73 citation-ready chunks from 8 pages.
Retriever: BM25 (stdlib)

Q: How do I install photonlab in editable mode from source?
A (grounded in the top chunk; your LLM would generate prose here):
   To try unreleased fixes, clone the repository and install it in editable
mode with the development extras.

```
git clone https://github.example/photonlab/photonlab.git
cd photonlab
python -m pip install --editable ".[dev]"
python -m pytest -q
```

   Source: PhotonLab SDK › Installation › Install from Source (docs.photonlab.example)
   Cite:   https://docs.photonlab.example/installation#install-from-source
````

## Quickstart (CLI)

Ingest a whole site from a config file:

```bash
citechunk ingest --config sources.toml --out-dir ./out
```

Or ad-hoc, without a config:

```bash
# from an explicit list of pages
citechunk ingest --title "Example Docs" --base-url https://example.com \
  --urls https://example.com/a https://example.com/b --id-prefix docs- --out corpus.json

# from a real sitemap.xml (or a sitemap-index; .xml or sitemap-sniffed bodies are walked)
citechunk ingest --title "Example Docs" --base-url https://example.com \
  --sitemap-url https://example.com/sitemap.xml --out corpus.json

# from an HTML "sitemap" page whose links list the content (optionally scoped)
citechunk ingest --title "Example Docs" --base-url https://example.com \
  --sitemap-url https://example.com/sitemap --link-container-id content --out corpus.json

# fully offline, from local .html / .htm / .md files in a directory
citechunk ingest --title "Example Docs" --base-url https://example.com \
  --html-dir ./pages --out corpus.json
```

Useful flags: `--jsonl` (config mode: write JSON Lines per source), `--cache-dir DIR` +
`--refresh` (cache fetched HTML by URL hash; force a refetch), `--delay`, `--retries`,
`--no-robots`, `--overlap`, `--short-policy {merge,drop,keep}`. Markdown files (`*.md`) in
a `--html-dir` are sectioned by their Markdown headings automatically.

## Configuration

A source is declared in TOML (`[[source]]`, one or more):

```toml
[[source]]
title = "Example Docs"          # breadcrumb root
base_url = "https://example.com"
id_prefix = "docs-"             # keeps ids unique across sources
sitemap_url = "https://example.com/sitemap"   # real sitemap.xml, or an HTML links page
link_container_id = "content"   # optional: only follow links inside <... id="content">

max_chunk_chars = 3200
min_chunk_chars = 40
overlap = 200                   # chars of sentence-tail overlap between split chunks;
                                # carved out of max_chunk_chars, so overlapped chunks
                                # still respect the maximum
short_policy = "merge"          # sections below min_chunk_chars: "merge" into the
                                # previous chunk (only while it stays within
                                # max_chunk_chars), "drop" them, or "keep" standalone

# Fetching etiquette and caching:
delay = 0.5                     # seconds slept between consecutive page fetches
retries = 2                     # extra attempts on transient failures (5xx/429/network)
respect_robots = true           # skip URLs disallowed by the site's robots.txt
cache_dir = ".cc-cache"         # cache fetched HTML here (keyed by URL SHA-256)

# Drop chrome that repeats across pages:
boilerplate_page_threshold = 5
boilerplate_leading_prefix = ""  # e.g. "^(?:back\\b.*?\\bback\\b\\s*)"

# Arbitrary fields stamped onto every record (schema is yours):
[source.metadata]
source_type = "external_reference"
authority_tier = 4
```

See [`examples/sources.toml`](examples/sources.toml) for a fully commented template.

## Output

`write_corpus` produces `{"version": 1, "records": [...]}` for a `.json` path, or one JSON
object per line for a `.jsonl` path. Each record (generated by `chunk_to_record`):

```json
{
  "id": "docs-kinetics-one-to-one",
  "title": "The 1:1 interaction model",
  "url": "https://example.com/kinetics#one-to-one",
  "citation": "Example Docs › Kinetics › The 1:1 interaction model (example.com)",
  "breadcrumbs": ["Example Docs", "Kinetics", "The 1:1 interaction model"],
  "parent_title": "Kinetics",
  "parent_url": "https://example.com/kinetics",
  "tags": ["docs", "example", "interaction", "kinetics", "model", "the"],
  "content": "k_obs = k_on * C + k_off describes the observed rate for a 1:1 interaction.",
  "embed_text": "Example Docs › Kinetics › The 1:1 interaction model (example.com)\n\nk_obs = k_on * C + k_off describes the observed rate for a 1:1 interaction.",
  "source_type": "external_reference"
}
```

`embed_text` is the `citation` + a blank line + the `content` — feed it straight to an
embedder so the vector carries its own provenance (the Anthropic *Contextual Retrieval*
idea). Any keys from `[source.metadata]` are merged in. `citechunk` stops at the corpus so
you can plug it into any retrieval stack.

## Adapters

Convert a chunk or record straight into a LangChain `Document` or a LlamaIndex `TextNode`.
The third-party import is lazy, so importing `citechunk` never requires either library —
a missing dep raises `ImportError` with the exact `pip install` hint.

```python
# requires: pip install 'citechunk[langchain]'
from citechunk import chunk_to_langchain_document
doc = chunk_to_langchain_document(chunk, {"source_type": "external_reference"},
                                  content_key="embed_text")
# doc.id, doc.page_content (the embed_text), doc.metadata (every other field + content)
```

```python
# requires: pip install 'citechunk[llamaindex]'
from citechunk import chunk_to_llamaindex_node
node = chunk_to_llamaindex_node(chunk, content_key="embed_text")
# node.id_, node.text (the embed_text), node.metadata
```

`record_to_langchain_document` / `record_to_llamaindex_node` do the same from an
already-built record dict. Pass `content_key="embed_text"` to embed the citation-prefixed
text while keeping plain `content` in metadata.

## Benchmarks

An offline, deterministic, stdlib-only comparison against a fixed-window chunker over 8
synthetic docs pages (`.venv/bin/python benchmarks/run.py`). Key rows:

| Metric                 |      citechunk |   fixed-window |
|------------------------|----------------|----------------|
| chunks                 |             73 |             15 |
| anchor_resolvable      |  97.3% (71/73) |    0.0% (0/15) |
| citation_depth ≥3      |  80.8% (59/73) |    0.0% (0/15) |
| boilerplate_rate       |   11.0% (8/73) | 100.0% (15/15) |
| BM25 hit@1             |  81.2% (13/16) | 100.0% (16/16) |
| BM25 hit@3             | 100.0% (16/16) | 100.0% (16/16) |

The fixed-window baseline *wins* hit@1 and ties hit@3 — with ~2 large (~3200-char) windows
per page, retrieving the right window is nearly the same problem as retrieving the right
page. But its "hit" is a 3000-char blob with a bare page URL, while citechunk's is a
section with a resolvable `url#anchor` and a breadcrumb trail: only one system can say
*where* the answer lives. See [`benchmarks/`](benchmarks/) for full methodology, metric
definitions, and honest caveats (including two citechunk warts the run surfaces).

## How it works

| Stage | Module | What it does |
|-------|--------|--------------|
| Sections | `sections` | `html.parser` splits on `<h1>`–`<h4>`; keeps `<pre>` verbatim, tables as `A \| B` rows, list markers; strips scripts/styles/`<title>`/comments; NFKC-normalizes; collapses whitespace. |
| Markdown | `markdown` | `extract_sections_markdown` sections Markdown by ATX/setext headings; fenced code kept verbatim; used for `*.md` inputs. |
| Chunks | `chunker` | One chunk per heading subtree with true-hierarchy breadcrumbs; oversize sections split paragraph → sentence → clause (code fences stay atomic); optional `length_fn` sizing and `overlap`; `short_policy` for undersized sections; `id` derived from the anchor so `id` and `url#anchor` stay in lock-step. |
| Boilerplate | `boilerplate` | Content repeated on ≥ N distinct pages is dropped; comparison optionally strips a leading nav prefix and digits so near-identical chrome collapses while distinct prose is kept. |
| Records | `records` | Chunk → plain dict + `embed_text` + your metadata. |
| Adapters | `adapters` | Record/chunk → LangChain `Document` or LlamaIndex `TextNode` (lazy optional imports). |
| Fetch | `fetch` | Optional `urllib` fetch + link extraction, real `sitemap.xml`/sitemap-index walking, `robots.txt`, retries, delay. |
| Pipeline | `pipeline` | Ties it together: source → pages (cached) → chunks → records → JSON/JSONL. |

## Design notes

- **Why heading-aware, not fixed windows?** Fixed-size windows shatter tables, code, and the
  heading→content binding that makes a citation resolvable. Splitting on the DOM heading
  hierarchy keeps a conceptual unit whole and gives every chunk a real anchor.
- **Why the standard library?** Portability and auditability. BeautifulSoup/lxml are great,
  but for heading-anchored extraction `html.parser` is enough and keeps the install
  dependency-free.
- **Citations, not just links.** The `breadcrumbs` + `url#anchor` pair is the web analogue of
  a page range; storing both means the assistant can render "Section › Subsection" and
  deep-link to the exact anchor.

## Limitations

- Heading-driven: pages that convey structure purely by CSS (no `<h*>` tags) chunk poorly.
- **Generated slug anchors may not resolve.** A heading without an `id` gets a slug-fallback
  fragment (e.g. `#key-features`) that will not exist in the source HTML, so a browser won't
  scroll to it — the benchmark measures exactly this (it costs ~2/73 on `anchor_resolvable`).
  Pages whose ids live on wrapping `<section>` elements (Sphinx style) are handled.
- Boilerplate filtering uses simple, explicit knobs (`boilerplate_page_threshold`,
  `boilerplate_leading_prefix`) — tune them per site rather than expecting magic. Chrome that is not
  heading-delimited (a page footer, typically) is appended to the last section's chunk
  rather than isolated and dropped; see the benchmark notes.
- Markdown ingestion covers common ATX/setext cases; exotic setext or YAML-frontmatter edge
  cases may section imperfectly.
- No JavaScript rendering — server-rendered HTML only.
- No embeddings/retrieval here by design; `citechunk` produces the corpus, you own the index.

## Development

```bash
pip install -e ".[dev]"
ruff check .
mypy citechunk
pytest -q
```

All three are green on every push (Python 3.11–3.14 in CI). See
[`CONTRIBUTING.md`](CONTRIBUTING.md) for the workflow and [`CHANGELOG.md`](CHANGELOG.md) for
the release history.

## License

[MIT](LICENSE) © Xinyang Wu
