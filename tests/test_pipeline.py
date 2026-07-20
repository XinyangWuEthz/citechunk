import json

import pytest

from citechunk import FetchedPage, Source, build_records
from citechunk import fetch as fetch_module
from citechunk import pipeline as pl
from citechunk.pipeline import resolve_page_urls, write_corpus


def test_build_records_end_to_end():
    page = FetchedPage(
        url="https://e.com/kinetics",
        title="Kinetics",
        html=(
            "<h1 id='top'>Kinetics</h1>"
            "<p>Overview of binding kinetics and rate constants here.</p>"
            "<h2 id='one'>1:1 model</h2>"
            "<p>k_obs = k_on times C plus k_off for a 1:1 interaction here.</p>"
        ),
    )
    source = Source(
        title="Docs",
        base_url="https://e.com",
        id_prefix="docs-",
        metadata={"source_type": "reference"},
    )
    records = build_records([page], source)
    assert records
    ids = [r["id"] for r in records]
    assert len(ids) == len(set(ids))
    assert all(r["source_type"] == "reference" for r in records)
    assert all(str(r["url"]).startswith("https://e.com/kinetics#") for r in records)


def test_build_records_drops_repeated_footer():
    footer = (
        "<h2 id='foot'>Footer</h2>"
        "<p>Site footer identical on every single page of this whole website.</p>"
    )
    pages = [
        FetchedPage(
            url=f"https://e.com/p{i}",
            title=f"Page {i}",
            html=(
                f"<h1 id='t'>Page {i}</h1>"
                f"<p>Unique body number {i} on a distinct topic here in detail.</p>"
                f"{footer}"
            ),
        )
        for i in range(6)
    ]
    records = build_records(pages, Source(title="Docs", base_url="https://e.com"))
    assert not any("Site footer identical" in str(r["content"]) for r in records)
    assert any("Unique body number 3" in str(r["content"]) for r in records)


def test_build_records_markdown_page():
    page = FetchedPage(
        url="https://e.com/guide",
        title="Guide",
        kind="markdown",
        html=(
            "# Guide\n\n"
            "Some intro prose describing the whole guide in enough detail here.\n\n"
            "## Setup\n\n"
            "Install the package and then configure it before you run anything.\n"
        ),
    )
    source = Source(title="Docs", base_url="https://e.com", id_prefix="g-")
    records = build_records([page], source)
    assert records
    assert any(str(r["url"]).endswith("#setup") for r in records)
    assert all(str(r["id"]).startswith("g-") for r in records)


def _record():
    return {"id": "a", "content": "hello", "url": "https://e.com/a#x"}


def test_write_corpus_json(tmp_path):
    out = tmp_path / "corpus.json"
    write_corpus([_record()], out)
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["version"] == 1
    assert data["records"][0]["id"] == "a"


def test_write_corpus_jsonl(tmp_path):
    out = tmp_path / "corpus.jsonl"
    write_corpus([_record(), {**_record(), "id": "b"}], out)
    lines = out.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert json.loads(lines[0])["id"] == "a"
    assert json.loads(lines[1])["id"] == "b"
    # No version wrapper.
    assert "version" not in json.loads(lines[0])


def _sitemap_source(**kw):
    kw.setdefault("sitemap_url", "https://e.com/sitemap")
    return Source(title="Docs", base_url="https://e.com", **kw)


def test_fetch_pages_cache_dir(tmp_path, monkeypatch):
    source = _sitemap_source(urls=("https://e.com/a",))
    calls = {"n": 0}

    def fake_fetch_html(url, **kw):
        calls["n"] += 1
        return "<h1>A</h1><p>Body content for page A goes right here.</p>"

    monkeypatch.setattr(pl, "fetch_html", fake_fetch_html)
    cache = str(tmp_path / "cache")

    pl.fetch_pages(source, cache_dir=cache)
    assert calls["n"] == 1
    # Second run hits the cache: no new fetch.
    pl.fetch_pages(source, cache_dir=cache)
    assert calls["n"] == 1
    # refresh=True refetches.
    pl.fetch_pages(source, cache_dir=cache, refresh=True)
    assert calls["n"] == 2


def test_fetch_pages_respects_robots(monkeypatch):
    source = Source(
        title="Docs",
        base_url="https://e.com",
        urls=("https://e.com/ok", "https://e.com/blocked"),
    )

    monkeypatch.setattr(
        pl, "fetch_html", lambda url, **kw: "<h1>T</h1><p>Some body text here now.</p>"
    )
    monkeypatch.setattr(
        pl.RobotsCache, "allowed", lambda self, url: "blocked" not in url
    )
    pages = pl.fetch_pages(source)
    urls = [p.url for p in pages]
    assert "https://e.com/ok" in urls
    assert "https://e.com/blocked" not in urls


def test_resolve_page_urls_detects_sitemap_xml(monkeypatch):
    source = _sitemap_source(sitemap_url="https://e.com/sitemap.xml")
    urlset = (
        '<?xml version="1.0"?>'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        "<url><loc>https://e.com/one</loc></url>"
        "<url><loc>https://e.com/two</loc></url>"
        "</urlset>"
    )
    # fetch_sitemap_urls resolves fetch_html from its own module.
    monkeypatch.setattr(fetch_module, "fetch_html", lambda url, **kw: urlset)
    urls = resolve_page_urls(source)
    assert urls == ("https://e.com/one", "https://e.com/two")


def test_resolve_page_urls_sniffs_sitemap_body(monkeypatch):
    # sitemap_url without .xml, but body sniffs as a urlset.
    source = _sitemap_source()
    urlset = (
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        "<url><loc>https://e.com/x</loc></url></urlset>"
    )
    monkeypatch.setattr(pl, "fetch_html", lambda url, **kw: urlset)
    monkeypatch.setattr(fetch_module, "fetch_html", lambda url, **kw: urlset)
    assert resolve_page_urls(source) == ("https://e.com/x",)


def test_resolve_page_urls_html_links(monkeypatch):
    source = _sitemap_source()
    html = '<a href="https://e.com/a">A</a><a href="https://e.com/b">B</a>'
    monkeypatch.setattr(pl, "fetch_html", lambda url, **kw: html)
    assert resolve_page_urls(source) == ("https://e.com/a", "https://e.com/b")


def test_fetch_pages_delay_between_pages(monkeypatch):
    source = Source(
        title="Docs",
        base_url="https://e.com",
        urls=("https://e.com/a", "https://e.com/b", "https://e.com/c"),
        delay=0.1,
        respect_robots=False,
    )
    monkeypatch.setattr(
        pl, "fetch_html", lambda url, **kw: "<h1>T</h1><p>Body text goes here now.</p>"
    )
    sleeps: list[float] = []
    monkeypatch.setattr(pl.time, "sleep", lambda s: sleeps.append(s))
    pl.fetch_pages(source)
    # Slept between the 3 pages: exactly 2 times, never before the first.
    assert sleeps == [0.1, 0.1]


def test_fetch_pages_no_delay_first(monkeypatch):
    source = Source(
        title="Docs",
        base_url="https://e.com",
        urls=("https://e.com/only",),
        delay=0.5,
        respect_robots=False,
    )
    monkeypatch.setattr(
        pl, "fetch_html", lambda url, **kw: "<h1>T</h1><p>One body of text here.</p>"
    )
    sleeps: list[float] = []
    monkeypatch.setattr(pl.time, "sleep", lambda s: sleeps.append(s))
    pl.fetch_pages(source)
    assert sleeps == []


def test_resolve_page_urls_needs_source(monkeypatch):
    with pytest.raises(ValueError):
        resolve_page_urls(Source(title="X", base_url="https://e.com"))


def test_build_records_same_title_pages_do_not_collide():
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
    ids = [r["id"] for r in records]
    assert len(ids) == len(set(ids))
    blob = " ".join(str(r["content"]) for r in records)
    assert "ALPHA body content" in blob
    assert "BRAVO body content" in blob


def test_build_records_still_drops_exact_duplicates():
    page = FetchedPage(
        url="https://e.com/a",
        title="A",
        html="<h1 id='t'>A</h1><p>Body content long enough to survive here.</p>",
    )
    source = Source(title="Docs", base_url="https://e.com")
    # The same page twice (e.g. a URL listed twice) is de-duplicated.
    assert len(build_records([page, page], source)) == len(
        build_records([page], source)
    )


def test_write_corpus_jsonl_empty_writes_empty_file(tmp_path):
    out = tmp_path / "empty.jsonl"
    write_corpus([], out)
    # No blank line: line-by-line JSONL consumers must see zero records.
    assert out.read_bytes() == b""


def test_resolve_page_urls_relative_links_use_sitemap_page_as_base(monkeypatch):
    html = '<div id="c"><a href="intro.html">I</a><a href="api.html">A</a></div>'
    monkeypatch.setattr(pl, "fetch_html", lambda url, **kw: html)
    source = Source(
        title="D",
        base_url="https://docs.e.com",
        sitemap_url="https://docs.e.com/guide/index.html",
        link_container_id="c",
    )
    assert resolve_page_urls(source) == (
        "https://docs.e.com/guide/intro.html",
        "https://docs.e.com/guide/api.html",
    )
