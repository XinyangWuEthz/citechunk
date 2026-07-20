import urllib.error
import urllib.request
from types import SimpleNamespace

import pytest

import citechunk.fetch as fetch
from citechunk import parse_links

SITEMAP = """
<div id="nav"><a href="/login">Login</a></div>
<div id="content">
  <a href="/a">A</a>
  <a href="https://e.com/b">B</a>
  <a href="mailto:x@y.z">Mail</a>
  <a href="/a">A duplicate</a>
  <a href="https://other.com/c">Other host</a>
</div>
"""


def test_parse_links_scoped_to_container():
    links = parse_links(SITEMAP, "https://e.com", container_id="content")
    assert links == ("https://e.com/a", "https://e.com/b")


def test_parse_links_all_when_no_container():
    links = parse_links(SITEMAP, "https://e.com")
    assert "https://e.com/login" in links
    assert "https://e.com/a" in links
    assert not any("mailto" in link for link in links)


def test_parse_links_same_host_false_keeps_other_host():
    links = parse_links(
        SITEMAP, "https://e.com", container_id="content", same_host=False
    )
    assert "https://other.com/c" in links


# --- fetch_html retries ---


class FakeResponse:
    def __init__(self, body):
        self._body = body
        self.headers = SimpleNamespace(get_content_charset=lambda: "utf-8")

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None


def http_error(code):
    return urllib.error.HTTPError("https://e.com/x", code, "boom", None, None)


def test_fetch_html_retries_then_succeeds(monkeypatch):
    errors = [urllib.error.URLError("connection refused"), http_error(503)]
    attempts = []
    delays = []

    def fake_urlopen(request, timeout=None):
        attempts.append(request.full_url)
        if errors:
            raise errors.pop(0)
        return FakeResponse(b"<p>ok</p>")

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(fetch.time, "sleep", delays.append)
    body = fetch.fetch_html("https://e.com/x", retries=2, backoff=0.5)
    assert body == "<p>ok</p>"
    assert len(attempts) == 3
    assert delays == [0.5, 1.0]


def test_fetch_html_404_raises_immediately(monkeypatch):
    attempts = []
    delays = []

    def fake_urlopen(request, timeout=None):
        attempts.append(request.full_url)
        raise http_error(404)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(fetch.time, "sleep", delays.append)
    with pytest.raises(urllib.error.HTTPError) as excinfo:
        fetch.fetch_html("https://e.com/x", retries=2)
    assert excinfo.value.code == 404
    assert len(attempts) == 1
    assert delays == []


def test_fetch_html_reraises_after_exhausted_retries(monkeypatch):
    attempts = []
    delays = []

    def fake_urlopen(request, timeout=None):
        attempts.append(request.full_url)
        raise urllib.error.URLError("host down")

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(fetch.time, "sleep", delays.append)
    with pytest.raises(urllib.error.URLError):
        fetch.fetch_html("https://e.com/x", retries=1, backoff=0.1)
    assert len(attempts) == 2
    assert delays == [0.1]


# --- parse_sitemap ---

URLSET_NS = """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url><loc>https://e.com/a</loc></url>
  <url><loc>
    https://e.com/b
  </loc></url>
</urlset>"""

INDEX_NS = """<?xml version="1.0" encoding="UTF-8"?>
<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <sitemap><loc>https://e.com/sitemap-1.xml</loc></sitemap>
  <sitemap><loc>https://e.com/sitemap-2.xml</loc></sitemap>
</sitemapindex>"""

URLSET_NO_NS = """<urlset>
  <url><loc>https://e.com/plain</loc></url>
  <url><loc>   </loc></url>
</urlset>"""


def test_parse_sitemap_urlset_with_namespace():
    result = fetch.parse_sitemap(URLSET_NS)
    assert result.page_urls == ("https://e.com/a", "https://e.com/b")
    assert result.sitemap_urls == ()


def test_parse_sitemap_index_with_namespace():
    result = fetch.parse_sitemap(INDEX_NS)
    assert result.page_urls == ()
    assert result.sitemap_urls == (
        "https://e.com/sitemap-1.xml",
        "https://e.com/sitemap-2.xml",
    )


def test_parse_sitemap_no_namespace_and_skips_empty_loc():
    result = fetch.parse_sitemap(URLSET_NO_NS)
    assert result.page_urls == ("https://e.com/plain",)


def test_parse_sitemap_rejects_garbage():
    with pytest.raises(ValueError, match="sitemap"):
        fetch.parse_sitemap("this is { not xml")


# --- looks_like_sitemap ---


def test_looks_like_sitemap_positive():
    assert fetch.looks_like_sitemap(URLSET_NS)
    assert fetch.looks_like_sitemap(INDEX_NS)


def test_looks_like_sitemap_negative():
    assert not fetch.looks_like_sitemap("<html><body>hi</body></html>")
    assert not fetch.looks_like_sitemap(("x" * 2000) + "<urlset>")


# --- fetch_sitemap_urls ---


def _serve(docs, fetched):
    def fake_fetch(url, **kwargs):
        fetched.append(url)
        return docs[url]

    return fake_fetch


def test_fetch_sitemap_urls_recurses_and_dedupes(monkeypatch):
    docs = {
        "https://e.com/sitemap.xml": """<sitemapindex>
            <sitemap><loc>https://e.com/child-1.xml</loc></sitemap>
            <sitemap><loc>https://e.com/child-2.xml</loc></sitemap>
        </sitemapindex>""",
        "https://e.com/child-1.xml": """<urlset>
            <url><loc>https://e.com/a</loc></url>
            <url><loc>https://e.com/shared</loc></url>
        </urlset>""",
        "https://e.com/child-2.xml": """<urlset>
            <url><loc>https://e.com/shared</loc></url>
            <url><loc>https://e.com/b</loc></url>
        </urlset>""",
    }
    fetched = []
    monkeypatch.setattr(fetch, "fetch_html", _serve(docs, fetched))
    urls = fetch.fetch_sitemap_urls("https://e.com/sitemap.xml")
    assert urls == ("https://e.com/a", "https://e.com/shared", "https://e.com/b")
    assert fetched == [
        "https://e.com/sitemap.xml",
        "https://e.com/child-1.xml",
        "https://e.com/child-2.xml",
    ]


def test_fetch_sitemap_urls_respects_max_depth(monkeypatch):
    docs = {
        "https://e.com/sitemap.xml": """<sitemapindex>
            <sitemap><loc>https://e.com/nested.xml</loc></sitemap>
        </sitemapindex>""",
        "https://e.com/nested.xml": """<sitemapindex>
            <sitemap><loc>https://e.com/leaf.xml</loc></sitemap>
        </sitemapindex>""",
        "https://e.com/leaf.xml": """<urlset>
            <url><loc>https://e.com/deep</loc></url>
        </urlset>""",
    }
    fetched = []
    monkeypatch.setattr(fetch, "fetch_html", _serve(docs, fetched))
    urls = fetch.fetch_sitemap_urls("https://e.com/sitemap.xml", max_depth=2)
    assert urls == ()
    assert fetched == ["https://e.com/sitemap.xml", "https://e.com/nested.xml"]


def test_fetch_sitemap_urls_self_reference_does_not_loop(monkeypatch):
    docs = {
        "https://e.com/sitemap.xml": """<sitemapindex>
            <sitemap><loc>https://e.com/sitemap.xml</loc></sitemap>
            <sitemap><loc>https://e.com/child.xml</loc></sitemap>
        </sitemapindex>""",
        "https://e.com/child.xml": """<urlset>
            <url><loc>https://e.com/a</loc></url>
        </urlset>""",
    }
    fetched = []
    monkeypatch.setattr(fetch, "fetch_html", _serve(docs, fetched))
    urls = fetch.fetch_sitemap_urls("https://e.com/sitemap.xml")
    assert urls == ("https://e.com/a",)
    assert fetched == ["https://e.com/sitemap.xml", "https://e.com/child.xml"]


# --- RobotsCache ---

ROBOTS_TXT = "User-agent: *\nDisallow: /private/\n"


def test_robots_cache_allows_blocks_and_caches(monkeypatch):
    calls = []

    def fake_fetch(url, **kwargs):
        calls.append(url)
        return ROBOTS_TXT

    monkeypatch.setattr(fetch, "fetch_html", fake_fetch)
    cache = fetch.RobotsCache("citechunk")
    assert cache.allowed("https://e.com/public") is True
    assert cache.allowed("https://e.com/private/x") is False
    assert cache.allowed("https://e.com/other") is True
    assert calls == ["https://e.com/robots.txt"]


def test_robots_cache_404_is_permissive(monkeypatch):
    calls = []

    def fake_fetch(url, **kwargs):
        calls.append(url)
        raise http_error(404)

    monkeypatch.setattr(fetch, "fetch_html", fake_fetch)
    cache = fetch.RobotsCache("citechunk")
    assert cache.allowed("https://e.com/private/x") is True
    assert cache.allowed("https://e.com/other") is True
    assert calls == ["https://e.com/robots.txt"]


def test_robots_cache_network_error_is_permissive_with_warning(monkeypatch, caplog):
    def fake_fetch(url, **kwargs):
        raise urllib.error.URLError("host down")

    monkeypatch.setattr(fetch, "fetch_html", fake_fetch)
    cache = fetch.RobotsCache("citechunk")
    with caplog.at_level("WARNING", logger="citechunk.fetch"):
        assert cache.allowed("https://e.com/private/x") is True
    assert any("robots.txt" in record.message for record in caplog.records)


# --- URL scheme allowlist / validation ---


def test_fetch_html_rejects_non_http_schemes():
    for url in ("file:///etc/passwd", "ftp://e.com/x", "data:text/html,hi"):
        with pytest.raises(ValueError, match="non-HTTP"):
            fetch.fetch_html(url)


def test_fetch_html_rejects_negative_retries():
    with pytest.raises(ValueError, match="retries"):
        fetch.fetch_html("https://e.com/x", retries=-1)


def test_parse_sitemap_drops_non_http_locs():
    xml = """<urlset>
      <url><loc>file:///etc/passwd</loc></url>
      <url><loc>https://e.com/ok</loc></url>
    </urlset>"""
    assert fetch.parse_sitemap(xml).page_urls == ("https://e.com/ok",)


def test_parse_links_resolves_relative_to_document_url():
    links = parse_links('<a href="page-b.html">B</a>', "https://e.com/docs/index.html")
    assert links == ("https://e.com/docs/page-b.html",)
