"""Gap-filling tests written during a test-quality review.

Failing tests here document real defects; passing ones close coverage gaps.
"""

import citechunk.fetch as fetch
import citechunk.pipeline as pl
from citechunk import (
    FetchedPage,
    HtmlSection,
    Source,
    build_records,
    chunk_page,
    extract_sections,
)
from citechunk.markdown import extract_sections_markdown

# =============================== FAILING =====================================


def test_duplicate_heading_text_same_page_is_not_dropped():
    """Two id-less <h2>Examples</h2> on one page collide on chunk id."""
    html = (
        "<h1 id='t'>API</h1><p>Intro paragraph with enough text to survive.</p>"
        "<h2>Examples</h2><p>FIRST example body text, distinctive marker one.</p>"
        "<h3>Other</h3><p>Filler body text in between the two Examples heads.</p>"
        "<h2>Examples</h2><p>SECOND example body text, distinctive marker two.</p>"
    )
    page = FetchedPage(url="https://e.com/api", title="API", html=html)
    records = build_records([page], Source(title="Docs", base_url="https://e.com"))
    blob = " ".join(str(r["content"]) for r in records)
    assert "FIRST example body" in blob
    assert "SECOND example body" in blob, "second duplicate-anchor section lost"


def test_two_pages_with_the_same_title_both_survive():
    """Chunk ids derive from page_title, not page_url: same-titled pages collide."""
    pages = [
        FetchedPage(
            url="https://e.com/a/",
            title="Introduction",
            html="<h1 id='i'>Introduction</h1><p>ALPHA body content for page A.</p>",
        ),
        FetchedPage(
            url="https://e.com/b/",
            title="Introduction",
            html="<h1 id='i'>Introduction</h1><p>BRAVO body content for page B.</p>",
        ),
    ]
    records = build_records(pages, Source(title="Docs", base_url="https://e.com"))
    blob = " ".join(str(r["content"]) for r in records)
    assert "ALPHA body content" in blob
    assert "BRAVO body content" in blob, "page B lost to a chunk-id collision"


def test_language_tagged_fence_stays_atomic():
    """```python fences are not recognised as code by the chunker."""
    body = "\n".join(f"call_function_number_{i}(argument_value_{i})" for i in range(60))
    md = f"# Guide\n\nIntro prose sentence here.\n\n```python\n{body}\n```\n"
    sections = extract_sections_markdown(md)
    chunks = chunk_page(
        sections, page_url="https://e.com/g", page_title="Guide", max_chunk_chars=400
    )
    for c in chunks:
        assert c.content.count("```") % 2 == 0, f"unbalanced fence: {c.content[:80]!r}"


def test_short_policy_merge_respects_max_chunk_chars():
    sections = [HtmlSection(2, "Big", "big", "x " * 200)]
    sections += [HtmlSection(2, f"S{i}", f"s{i}", f"tiny body {i}") for i in range(40)]
    chunks = chunk_page(
        tuple(sections),
        page_url="https://e.com/p",
        page_title="P",
        max_chunk_chars=500,
        min_chunk_chars=40,
        short_policy="merge",
    )
    biggest = max(len(c.content) for c in chunks)
    assert biggest <= 500, f"merge produced a {biggest}-char chunk (max 500)"


def test_overlap_respects_max_chunk_chars():
    text = " ".join(f"Sentence {i} about kinetics data here." for i in range(80))
    chunks = chunk_page(
        (HtmlSection(2, "O", "o", text),),
        page_url="https://e.com/p",
        page_title="P",
        max_chunk_chars=300,
        overlap=100,
    )
    biggest = max(len(c.content) for c in chunks)
    assert biggest <= 300, f"overlap produced a {biggest}-char chunk (max 300)"


def test_relative_sitemap_links_resolve_against_the_sitemap_page(monkeypatch):
    html = '<div id="c"><a href="intro.html">I</a><a href="api.html">A</a></div>'
    monkeypatch.setattr(pl, "fetch_html", lambda url, **kw: html)
    src = Source(
        title="D",
        base_url="https://docs.e.com",
        sitemap_url="https://docs.e.com/guide/index.html",
        link_container_id="c",
    )
    assert pl.resolve_page_urls(src) == (
        "https://docs.e.com/guide/intro.html",
        "https://docs.e.com/guide/api.html",
    )


# =============================== PASSING =====================================


def test_hard_split_preserves_every_character():
    words = [f"w{i}" for i in range(600)]
    text = " ".join(words)
    chunks = chunk_page(
        (HtmlSection(2, "W", "w", text),),
        page_url="https://e.com/p",
        page_title="P",
        max_chunk_chars=200,
    )
    assert "".join(c.content for c in chunks) == text


def test_unterminated_markdown_fence_keeps_content():
    sections = extract_sections_markdown("# Top\n\n```\nunclosed code line MARKER\n")
    assert any("MARKER" in s.text for s in sections)


def test_html_pre_oversized_fence_stays_balanced():
    code = "\n".join(f"row_of_code_number_{i} = {i}" for i in range(60))
    sections = extract_sections(f"<h1>C</h1><pre>{code}</pre>")
    chunks = chunk_page(
        sections, page_url="https://e.com/p", page_title="C", max_chunk_chars=300
    )
    for c in chunks:
        assert c.content.count("```") % 2 == 0


def test_cache_returns_cached_body_and_refresh_rewrites_it(tmp_path, monkeypatch):
    bodies = iter(
        [
            "<h1>A</h1><p>ORIGINAL body content for the page here.</p>",
            "<h1>A</h1><p>UPDATED body content for the page here.</p>",
        ]
    )
    monkeypatch.setattr(pl, "fetch_html", lambda url, **kw: next(bodies))
    src = Source(
        title="D",
        base_url="https://e.com",
        urls=("https://e.com/a",),
        respect_robots=False,
    )
    cache = str(tmp_path / "c")
    pl.fetch_pages(src, cache_dir=cache)
    assert "ORIGINAL" in pl.fetch_pages(src, cache_dir=cache)[0].html
    assert "UPDATED" in pl.fetch_pages(src, cache_dir=cache, refresh=True)[0].html
    assert "UPDATED" in pl.fetch_pages(src, cache_dir=cache)[0].html


def test_robots_blocks_through_the_real_robotscache(monkeypatch):
    monkeypatch.setattr(
        fetch, "fetch_html", lambda url, **kw: "User-agent: *\nDisallow: /private/\n"
    )
    monkeypatch.setattr(
        pl, "fetch_html", lambda url, **kw: "<h1>T</h1><p>Body text goes here.</p>"
    )
    src = Source(
        title="D",
        base_url="https://e.com",
        urls=("https://e.com/ok", "https://e.com/private/secret"),
    )
    assert [p.url for p in pl.fetch_pages(src)] == ["https://e.com/ok"]
