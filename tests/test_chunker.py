import re

from citechunk import HtmlSection, chunk_page, slugify

SECTIONS = (
    HtmlSection(
        heading_level=1,
        heading_text="Kinetics",
        anchor_id="top",
        text="Overview of binding kinetics and the rate constants involved.",
    ),
    HtmlSection(
        heading_level=2,
        heading_text="The 1:1 interaction model",
        anchor_id="one-to-one",
        text="k_obs = k_on * C + k_off describes the observed rate for a 1:1 model.",
    ),
)


def test_slugify():
    assert slugify("The 1:1 interaction model!") == "the-1-1-interaction-model"


def test_chunk_page_builds_citable_chunks():
    chunks = chunk_page(
        SECTIONS,
        page_url="https://example.com/kinetics",
        page_title="Kinetics",
        source_title="Example Docs",
        id_prefix="docs-",
    )
    model = next(c for c in chunks if c.url.endswith("#one-to-one"))
    assert model.id == "docs-kinetics-one-to-one"
    assert re.fullmatch(r"[A-Za-z0-9_-]+", model.id)
    assert model.breadcrumbs == (
        "Example Docs",
        "Kinetics",
        "The 1:1 interaction model",
    )
    assert (
        model.citation
        == "Example Docs › Kinetics › The 1:1 interaction model (example.com)"
    )
    assert model.parent_title == "Kinetics"
    assert model.parent_url == "https://example.com/kinetics"
    assert "k_obs" in model.content


def test_chunk_page_without_prefix_or_source_title():
    chunks = chunk_page(
        SECTIONS, page_url="https://example.com/kinetics", page_title="Kinetics"
    )
    model = next(c for c in chunks if c.url.endswith("#one-to-one"))
    assert model.id == "kinetics-one-to-one"
    assert model.breadcrumbs == ("Kinetics", "The 1:1 interaction model")
    assert model.citation == "Kinetics › The 1:1 interaction model (example.com)"


def test_min_chunk_chars_drops_short_sections():
    short = (HtmlSection(2, "Tiny", "tiny", "too short"),)
    assert chunk_page(short, page_url="https://e.com/p", page_title="P") == ()


def test_oversized_section_splits_on_sentences():
    text = ". ".join(f"Sentence number {i} about binding" for i in range(200)) + "."
    sections = (HtmlSection(2, "Big", "big", text),)
    chunks = chunk_page(
        sections, page_url="https://e.com/p", page_title="P", max_chunk_chars=500
    )
    assert len(chunks) > 1
    assert all(len(c.content) <= 700 for c in chunks)
