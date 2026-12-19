# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.2.1] - 2026-12-19

### Changed

- README: PyPI install instructions (Python 3.11+, optional extras, uv) and a
  Python-versions badge read from PyPI. No code changes.

## [0.2.0] - 2026-07-18

### Added

- True heading-hierarchy breadcrumbs and citations (h3 nests under h2).
- Block-aware extraction — fenced code blocks preserved verbatim, tables as
  "A | B" rows, list markers.
- Pluggable `length_fn` for token-based sizing.
- Chunk overlap.
- Short-section merge policy (`short_policy=merge|drop|keep`).
- CJK-aware sentence splitting and Unicode slugs.
- `embed_text` field (citation-prefixed content for embedding).
- Real sitemap.xml + sitemap-index support.
- robots.txt respect.
- Fetch retries with backoff.
- Per-request delay.
- Local HTML cache for incremental re-ingestion.
- Markdown ingestion (`extract_sections_markdown`).
- Configurable heading depth via `extract_sections(max_heading_level=...)`
  (default 4; also on `extract_sections_markdown`).
- JSONL corpus output.
- LangChain & LlamaIndex adapters (optional extras).
- `py.typed` marker.
- CI and PyPI trusted-publishing workflows.
- `Source` now validates its numeric fields (`retries`, `delay`, chunk sizes,
  `overlap`) at construction; invalid TOML values fail fast with the file
  named instead of crashing deep in the pipeline.

### Changed

- Min-size sections are now merged into the previous chunk by default instead
  of dropped — but only while the merged chunk stays within `max_chunk_chars`;
  short sections that would overflow it are kept standalone.
- `overlap` is carved out of `max_chunk_chars`: overlapped chunks respect the
  configured maximum instead of growing up to `max + overlap`, and an overlap
  tail can never contain (or re-flow) a code fence, nor duplicate an entire
  preceding chunk.
- Chunk ids are unique: repeated headings on one page get `-2`, `-3` ordinal
  suffixes, and `build_records` disambiguates cross-page id collisions (two
  pages with the same title) instead of silently dropping the later chunks.
- Relative links on an HTML sitemap page now resolve against the sitemap
  page's own URL (`parse_links` uses standard `urljoin` semantics instead of
  forcing a trailing slash onto the base).
- `fetch_html` only fetches `http`/`https` URLs; sitemap `<loc>` entries with
  other schemes (`file://`, `ftp://`, `data:`) are dropped, closing a
  local-file-read hole via hostile sitemaps.
- In `--config` mode every explicitly passed CLI flag (including
  `--max-chunk-chars`, `--min-chunk-chars`, and `--id-prefix`) now overrides
  the TOML value, and explicit defaults such as `--delay 0` win too; colliding
  per-source output filenames are rejected up front instead of silently
  overwriting an earlier source's corpus.
- The sdist file list is pinned in `pyproject.toml` so local builds cannot
  ship stray untracked files.

### Fixed

- Double HTML-unescaping of character references.
- Silent loss of undersized trailing split parts.
- Self-closing `<script/>`/`<style/>`/`<title/>` tags no longer swallow the
  entire rest of the document.
- An unclosed `<pre>` or heading tag no longer discards the remaining page:
  headings implicitly close at the next block element (browser behavior) and
  a dangling `<pre>` buffer is flushed at end of input.
- An empty element's `id` (e.g. `<div id="ads"></div>` or a void `<img id>`)
  is no longer adopted as the anchor of an unrelated later heading.
- Code fences with an info string (```` ```python ````) and `~~~` fences are
  now recognized by the chunker: they stay atomic and are re-fenced with the
  info string preserved when split, instead of being sentence-split mid-token.
- Unterminated Markdown frontmatter (a leading `---` with no closing `---`
  or `...`) no longer consumes the whole document; CRLF input is normalized.
- Duplicate Markdown heading anchors can no longer collide with a real
  `Foo-1` heading and drop a section.
- Writing an empty record list to `.jsonl` produces an empty file instead of
  a single blank line that breaks line-by-line parsers.
- `retries = -1` now raises a clear `ValueError` instead of a bare
  `AssertionError` from inside the retry loop.
- `<title>` text leaking into the first section. Because the leaked title is
  page-specific, it gave every page's otherwise-identical nav chunk a unique
  prefix and defeated cross-page boilerplate detection entirely; the benchmark
  suite's boilerplate rate dropped from 19.8% to 11.0% once `<title>` was
  skipped during extraction.

## [0.1.0] - 2026-07-14

### Added

- Initial release: citation-ready HTML chunking for RAG — section extraction,
  size-bounded chunking, boilerplate stripping, URL fetching, and a CLI.
