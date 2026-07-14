# citechunk

**Turn hierarchical HTML into citation-ready chunks for retrieval-augmented generation (RAG).**

Most HTML chunkers split on character counts and throw away structure. `citechunk`
splits on the document's own heading hierarchy and keeps the structure that lets an
assistant **cite** a source instead of only answering from it: every chunk carries a
stable id, a resolvable `url#anchor`, a human-readable citation, and a breadcrumb
trail — the web equivalent of "Chapter 3, pp. 42–44" for content that has section
anchors instead of page numbers.

- **Zero runtime dependencies** — standard library only (`html.parser`, `urllib`, `tomllib`).
- **Semantic, heading-aware chunking** — one chunk per `<h2>`/`<h3>` subtree, split on
  sentence boundaries only when oversized; never mid-heading.
- **First-class citations** — `citation` string + `url#anchor` + `breadcrumbs` on every chunk.
- **Boilerplate filtering** — drops headers/footers/nav that repeat across pages, while
  keeping genuinely distinct sections that merely share a heading (e.g. per-page references).
- **Works offline** — the core operates on HTML strings; fetching is optional.

Python 3.11+.

## Install

```bash
pip install citechunk           # from PyPI (once published)
# or, from a clone:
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
    print(chunk.id)          # docs-kinetics-one-to-one
    print(chunk.url)         # https://example.com/kinetics#one-to-one
    print(chunk.citation)    # Example Docs › Kinetics › The 1:1 interaction model (example.com)
    print(chunk.breadcrumbs) # ('Example Docs', 'Kinetics', 'The 1:1 interaction model')

record = chunk_to_record(chunks[-1], metadata={"source_type": "external_reference"})
```

A retrieved chunk then lets your LLM answer *and* attribute:

> In a 1:1 interaction model the analyte binds a single ligand site, so the
> sensorgram follows a single exponential with observed rate k_obs = k_on·C + k_off.
>
> Source: Example Docs › Kinetics › The 1:1 interaction model (example.com)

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

# from a "sitemap" page whose links list the content (optionally scoped to a container)
citechunk ingest --title "Example Docs" --base-url https://example.com \
  --sitemap-url https://example.com/sitemap --link-container-id content --out corpus.json

# fully offline, from local .html files
citechunk ingest --title "Example Docs" --base-url https://example.com \
  --html-dir ./pages --out corpus.json
```

## Configuration

A source is declared in TOML (`[[source]]`, one or more):

```toml
[[source]]
title = "Example Docs"          # breadcrumb root
base_url = "https://example.com"
id_prefix = "docs-"             # keeps ids unique across sources
sitemap_url = "https://example.com/sitemap"   # or set `urls = [...]`
link_container_id = "content"   # optional: only follow links inside <... id="content">
max_chunk_chars = 3200
min_chunk_chars = 40

# Optional: drop cross-page chrome. A leading breadcrumb/nav prefix that varies
# only by page name can be stripped before comparison.
boilerplate_page_threshold = 5
boilerplate_leading_prefix = ""  # e.g. "^(?:back\\b.*?\\bback\\b\\s*)"

# Arbitrary fields stamped onto every record (schema is yours):
[source.metadata]
source_type = "external_reference"
authority_tier = 4
```

## Output

`write_corpus` produces `{"version": 1, "records": [...]}`; each record:

```json
{
  "id": "docs-kinetics-one-to-one",
  "title": "The 1:1 interaction model",
  "url": "https://example.com/kinetics#one-to-one",
  "citation": "Example Docs › Kinetics › The 1:1 interaction model (example.com)",
  "breadcrumbs": ["Example Docs", "Kinetics", "The 1:1 interaction model"],
  "parent_title": "Kinetics",
  "parent_url": "https://example.com/kinetics",
  "tags": ["docs", "interaction", "kinetics", "model"],
  "content": "k_obs = k_on * C + k_off describes the observed rate ..."
}
```

Any keys from `[source.metadata]` are merged in. Feed these records to your own
embedder / vector index / prompt builder — `citechunk` stops at the corpus so you can
plug it into any retrieval stack.

## How it works

| Stage | Module | What it does |
|-------|--------|--------------|
| Sections | `sections` | `html.parser` splits on `<h1>`–`<h4>`; strips scripts/styles/comments; HTML-unescapes; NFKC-normalizes; collapses whitespace. |
| Chunks | `chunker` | One chunk per heading subtree; oversize sections split on sentence boundaries; id derived from the anchor so `id` and `url#anchor` stay in lock-step. |
| Boilerplate | `boilerplate` | Content repeated on ≥ N distinct pages is dropped; comparison optionally strips a leading nav prefix and digits so near-identical chrome collapses while distinct prose is kept. |
| Records | `records` | Chunk → plain dict, plus your metadata. |
| Fetch | `fetch` | Optional `urllib` fetch + link extraction (optionally scoped to a container element). |
| Pipeline | `pipeline` | Ties it together: source → pages → chunks → records → JSON. |

## Design notes

- **Why heading-aware, not fixed windows?** Fixed-size windows shatter tables, equations,
  and the heading→content binding that makes a citation resolvable. Splitting on the DOM
  heading hierarchy keeps a conceptual unit whole and gives every chunk a real anchor.
- **Why the standard library?** Portability and auditability. BeautifulSoup/lxml are great,
  but for heading-anchored extraction `html.parser` is enough and keeps the install
  dependency-free.
- **Citations, not just links.** The `breadcrumbs` + `url#anchor` pair is the web analogue
  of a page range; storing both means the assistant can render "Section › Subsection" and
  deep-link to the exact anchor.

## Limitations

- Heading-driven: pages that convey structure purely by CSS (no `<h*>` tags) chunk poorly.
- The optional link-container scoping and boilerplate leading-prefix are simple, explicit
  knobs — tune them per site rather than expecting magic.
- No embeddings/retrieval here by design; `citechunk` produces the corpus, you own the index.

## Development

```bash
pip install -e ".[dev]"
pytest
ruff check .
```

## License

[MIT](LICENSE) © Xinyang Wu
