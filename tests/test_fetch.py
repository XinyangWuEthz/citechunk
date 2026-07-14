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
