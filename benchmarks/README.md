# citechunk benchmarks

A reproducible, offline, stdlib-only comparison of **citechunk** against a
**fixed-window** chunker on 8 synthetic documentation pages (a fictional
Sphinx/Docusaurus-style docs site for a "photonlab" instrument SDK). No
network, no third-party packages, no randomness — every run produces the
same numbers.

## How to run

From the repository root:

```bash
.venv/bin/python benchmarks/run.py
```

Runs in well under a second and prints the markdown table below.

## The two systems

- **citechunk** — `extract_sections` + `chunk_page` (all sizing defaults) +
  `drop_boilerplate` (default config) via the public API. `source_title`
  is set to `"PhotonLab SDK"` because the real pipeline (`build_records`)
  always supplies `Source.title`; everything else is left at defaults.
- **fixed-window** — the *same* extracted plain text (section headings and
  bodies joined, so both systems see identical normalization), split into
  3200-char windows with 200-char overlap, cutting at the nearest
  whitespace. Window URLs are the bare page URL with no fragment, which is
  the honest behavior of a fixed-window chunker: it has no idea where in
  the page a window came from.

The fixtures deliberately include: identical header/nav/footer chrome on
every page, `h1>h2>h3` nesting with `id` attributes on most headings (two
headings intentionally have none, to exercise the slug fallback), tables,
multi-line indented `<pre>` code blocks, Chinese prose sections, one page
of very long unbroken prose, and one Sphinx-style page where ids live on
wrapping `<section>` elements instead of the headings.

## Results

Output of a real run (2026-07-18, citechunk 0.2.0):

| Metric                 |      citechunk |   fixed-window |
|------------------------|----------------|----------------|
| chunks                 |             73 |             15 |
| anchor_resolvable [1]  |  97.3% (71/73) |    0.0% (0/15) |
| citation_depth ≥3 [2]  |  80.8% (59/73) |    0.0% (0/15) |
| clean_starts [3]       |  93.2% (68/73) |   60.0% (9/15) |
| intact_code_fences [4] | 100.0% (18/18) | 100.0% (18/18) |
| boilerplate_rate [5]   |   11.0% (8/73) | 100.0% (15/15) |
| BM25 hit@1 [6]         |  81.2% (13/16) | 100.0% (16/16) |
| BM25 hit@3 [6]         | 100.0% (16/16) | 100.0% (16/16) |

**Where the baseline wins or ties, plainly stated:** the fixed-window
baseline ties on `intact_code_fences` (its 3200-char windows happened
never to land inside a fence on these fixtures) and *wins outright* on
BM25 hit@1 (16/16 vs 13/16) while tying at hit@3. With only ~2 large
windows per page, retrieving the right *window* is nearly the same problem
as retrieving the right *page*, and big chunks almost always contain the
answer snippet. Hit@k rewards coarse chunks; what it does not capture is
that the baseline's "hit" is a ~3000-char blob with a bare page URL, while
citechunk's is a section with a resolvable `url#anchor` and a citation
trail. Where the baseline structurally cannot compete is citations
(0% resolvable anchors, 0% breadcrumbs — it has neither) and boilerplate
(every window drags nav or footer chrome along).

**Honest citechunk warts the run surfaces** (also printed by the script):

- The two headings without `id` attributes get slug-fallback anchors
  (`#key-features`, `#plotting-the-trace`) that do **not** exist in the
  source HTML — a browser will not scroll to them. That is the documented
  trade-off of the slug fallback, and it costs citechunk 2/73 on
  `anchor_resolvable`.
- `boilerplate_rate` is 11.0%, not 0%: the page footer is not
  heading-delimited, so its text is appended to each page's *last* section
  chunk — all 8 flagged chunks are those merged footers. (An earlier run of
  this benchmark caught a worse cause: `<head><title>` text leaked into
  every level-0 section, giving each nav chunk a page-specific prefix that
  defeated the content-hash filter entirely. That bug is fixed — `<title>`
  is now skipped during extraction — which is what took the rate down from
  19.8% and the chunk count from 81 to 73.)
- 3 hit@1 misses (`pip install`, `如何设置采样率`, noise models): with
  fine-grained chunks, BM25 sometimes ranks a neighboring section first.

## Metric definitions

1. **anchor_resolvable** — % of chunks whose URL fragment exists verbatim
   in the source HTML as an `id=` (any element) or `<a name=>` value.
   Footnote: baseline chunks have no fragment and count as **not**
   resolvable (a bare page URL does not locate the chunk's content within
   the page). citechunk level-0 (pre-heading) chunks also have no fragment
   but count as resolvable, because for them the bare page URL is the
   correct, fully-resolving citation — the content genuinely sits at the
   top of the page.
2. **citation_depth** — % of chunks whose breadcrumb trail has ≥ 3 levels
   (e.g. *source › page › section*). The baseline produces no breadcrumbs
   at all, so it scores 0% by construction; that is the point of the
   metric, not an artifact.
3. **clean_starts** — % of chunks whose content starts at a
   sentence/structure boundary. Heuristic: the first non-whitespace
   character is an uppercase letter, a CJK character (U+3000–U+303F,
   U+3400–U+4DBF, U+4E00–U+9FFF), a list/table/code marker
   (`-`, `|`, `` ` ``, `#`, `*`), or a digit at the start of a line.
4. **intact_code_fences** — % of the fixtures' `<pre>` blocks whose full
   verbatim body appears in **exactly one** chunk of its page, with the
   triple-backtick fences balanced in that chunk. (An earlier first-line
   heuristic falsely flagged a block whose first line also appeared in a
   table on the same page; full-body matching removes that artifact.)
5. **boilerplate_rate** — % of chunks containing either shared chrome
   marker: `Docs Home` (nav) or `Built with DocForge` (footer). Lower is
   better.
6. **BM25 hit@1 / hit@3** — 16 fixed (query, must-contain-snippet) pairs,
   two per fixture page, two of them in Chinese, written together with the
   fixtures **before** either system was scored. BM25 (k1=1.5, b=0.75) is
   implemented in `run.py`; tokens are lowercase `[a-z0-9_]+` runs plus
   every CJK character as its own token. Each system is indexed on the
   text it would hand to an embedder — citechunk's `embed_text`
   (citation-prefixed content, the field the library documents for
   embedding) and the baseline's raw window text. A retrieved chunk is a
   hit iff its displayed `content` contains the snippet verbatim.

## What this does not measure

- **No embedding-model evaluation.** BM25 is a lexical proxy; dense
  retrievers may rank either system differently (citechunk's
  `embed_text` provenance prefix is designed for that setting).
- **Synthetic fixtures.** Eight hand-written pages, deterministic by
  design. Real sites have messier markup, deeper nesting, and far more
  pages; absolute percentages here should not be quoted as expected
  production numbers.
- **Chunk-size confound in hit@k.** With ~2 windows per page, the baseline
  wins hit@1 partly because its chunks are ~5× larger. The metric pair
  (hit@k together with anchor/citation/boilerplate metrics) is the honest
  read: retrieval parity at k=3, but only one system can say *where* the
  answer lives.
- **No answer-quality or context-window-cost eval.** Nothing here measures
  how an LLM performs when fed 3000-char blobs vs targeted sections.
