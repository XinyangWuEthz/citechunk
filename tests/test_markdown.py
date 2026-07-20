from citechunk.markdown import extract_sections_markdown


def outline(sections):
    return [(s.heading_level, s.heading_text, s.anchor_id) for s in sections]


DOC = """\
Intro before any heading.

# Guide

Welcome.

## Setup

Install it.

### Details

Deep dive.
"""


def test_basic_multi_level_doc():
    sections = extract_sections_markdown(DOC)
    assert outline(sections) == [
        (0, "", ""),
        (1, "Guide", "guide"),
        (2, "Setup", "setup"),
        (3, "Details", "details"),
    ]
    assert sections[0].text == "Intro before any heading."
    assert sections[2].text == "Install it."


def test_fenced_code_is_verbatim_and_not_headings():
    text = (
        "# Real\n"
        "\n"
        "```python\n"
        "# not a heading\n"
        "    indented = True\n"
        "```\n"
        "\n"
        "After.\n"
    )
    sections = extract_sections_markdown(text)
    assert outline(sections) == [(1, "Real", "real")]
    body = sections[0].text
    assert body.startswith("```python\n")
    assert "# not a heading" in body
    assert "    indented = True" in body
    assert "After." in body


def test_tilde_fences():
    text = "# Top\n~~~\n## nope\n```\nstill fenced\n~~~\nout\n"
    sections = extract_sections_markdown(text)
    assert outline(sections) == [(1, "Top", "top")]
    assert "## nope" in sections[0].text
    assert "still fenced" in sections[0].text
    assert "out" in sections[0].text


def test_duplicate_heading_slugs_are_suffixed():
    text = "## Setup\n\na\n\n## Setup\n\nb\n\n## Setup\n\nc\n"
    anchors = [s.anchor_id for s in extract_sections_markdown(text)]
    assert anchors == ["setup", "setup-1", "setup-2"]


def test_cjk_heading_slug_is_non_empty():
    sections = extract_sections_markdown("# 安装指南\n\n正文。\n")
    assert sections[0].anchor_id == "安装指南"


def test_frontmatter_is_skipped():
    text = "---\ntitle: Secret\ntags: [a, b]\n---\n# Visible\n\nBody.\n"
    sections = extract_sections_markdown(text)
    assert outline(sections) == [(1, "Visible", "visible")]
    assert "Secret" not in sections[0].text


def test_setext_headings():
    text = "Title\n=====\n\nSub\n---\n\nBody.\n"
    sections = extract_sections_markdown(text)
    assert outline(sections) == [(1, "Title", "title"), (2, "Sub", "sub")]
    assert sections[1].text == "Body."


def test_hr_after_blank_line_is_not_a_heading():
    text = "# Sec\n\nabove\n\n---\n\nbelow\n"
    sections = extract_sections_markdown(text)
    assert outline(sections) == [(1, "Sec", "sec")]
    assert sections[0].text == "above\n\n---\n\nbelow"


def test_max_heading_level_demotes_deeper_atx():
    text = "# Top\n\n## Mid\n\n### Deep\n\ntail\n"
    sections = extract_sections_markdown(text, max_heading_level=2)
    assert outline(sections) == [(1, "Top", "top"), (2, "Mid", "mid")]
    assert sections[1].text == "### Deep\n\ntail"


def test_trailing_closing_hashes_stripped():
    sections = extract_sections_markdown("## Title ##\n\nBody.\n")
    assert sections[0].heading_text == "Title"
    assert sections[0].anchor_id == "title"


def test_preamble_becomes_level_zero_section():
    sections = extract_sections_markdown("Just intro text.\n\n# H\n\nBody.\n")
    assert sections[0].heading_level == 0
    assert sections[0].heading_text == ""
    assert sections[0].anchor_id == ""
    assert sections[0].text == "Just intro text."


def test_unterminated_leading_hr_does_not_swallow_document():
    sections = extract_sections_markdown("---\n\n# Title\n\nBody text here.\n")
    assert (1, "Title", "title") in outline(sections)
    assert any("Body text here." in s.text for s in sections)


def test_frontmatter_closed_by_yaml_end_of_document_marker():
    sections = extract_sections_markdown("---\ntitle: x\n...\n\n# H\n\nbody\n")
    assert outline(sections) == [(1, "H", "h")]
    assert sections[0].text == "body"


def test_crlf_frontmatter_and_headings():
    text = "---\r\ntitle: My Post\r\n---\r\n\r\n# Heading\r\n\r\nBody.\r\n"
    sections = extract_sections_markdown(text)
    assert outline(sections) == [(1, "Heading", "heading")]
    assert sections[0].text == "Body."
    assert "My Post" not in sections[0].text


def test_duplicate_slug_suffix_skips_anchors_taken_by_real_headings():
    text = "# Foo\n\na\n\n# Foo-1\n\nb\n\n# Foo\n\nc\n"
    anchors = [s.anchor_id for s in extract_sections_markdown(text)]
    assert anchors == ["foo", "foo-1", "foo-2"]
