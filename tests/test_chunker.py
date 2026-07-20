import itertools
import re

import pytest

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


def _words(text: str) -> int:
    return len(text.split())


# -- slugify ------------------------------------------------------------------


def test_slugify_ascii_unchanged():
    assert slugify("The 1:1 interaction model!") == "the-1-1-interaction-model"


def test_slugify_cjk_non_empty():
    assert slugify("动力学") == "动力学"
    assert slugify("反应 动力学") == "反应-动力学"


# -- core citable chunks ------------------------------------------------------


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


def test_h1_equal_page_title_is_deduped():
    chunks = chunk_page(
        SECTIONS, page_url="https://example.com/kinetics", page_title="Kinetics"
    )
    top = next(c for c in chunks if c.url.endswith("#top"))
    assert top.breadcrumbs == ("Kinetics",)
    assert top.citation == "Kinetics (example.com)"


# -- nested hierarchy ---------------------------------------------------------


def test_nested_h3_under_h2_breadcrumbs_and_close():
    sections = (
        HtmlSection(2, "Methods", "methods", "Body about methods."),
        HtmlSection(3, "Sampling", "sampling", "Body about sampling."),
        HtmlSection(3, "Analysis", "analysis", "Body about analysis."),
        HtmlSection(2, "Results", "results", "Body about results."),
        HtmlSection(3, "Tables", "tables", "Body about tables."),
    )
    chunks = chunk_page(
        sections,
        page_url="https://e.com/p",
        page_title="Study",
        source_title="Docs",
        min_chunk_chars=1,
    )
    by_anchor = {c.url.rsplit("#", 1)[-1]: c for c in chunks}
    assert by_anchor["sampling"].breadcrumbs == ("Docs", "Study", "Methods", "Sampling")
    assert by_anchor["analysis"].breadcrumbs == (
        "Docs",
        "Study",
        "Methods",
        "Analysis",
    )
    # Entering the second h2 closes the previous h3: Tables sits under Results.
    assert by_anchor["tables"].breadcrumbs == ("Docs", "Study", "Results", "Tables")
    assert (
        by_anchor["tables"].citation
        == "Docs › Study › Results › Tables (e.com)"
    )


# -- level-0 sections ---------------------------------------------------------


def test_level_zero_section_has_no_fragment():
    sections = (
        HtmlSection(0, "", "", "Intro paragraph before any heading appears here."),
    )
    chunks = chunk_page(
        sections, page_url="https://e.com/p", page_title="Page", id_prefix="x-"
    )
    assert len(chunks) == 1
    assert chunks[0].url == "https://e.com/p"
    assert "#" not in chunks[0].url
    assert chunks[0].id == "x-page"
    assert chunks[0].title == "Page"
    assert chunks[0].breadcrumbs == ("Page",)


# -- splitting: sentences, CJK, clauses, hard -------------------------------


def test_oversized_section_splits_on_sentences():
    text = ". ".join(f"Sentence number {i} about binding" for i in range(200)) + "."
    sections = (HtmlSection(2, "Big", "big", text),)
    chunks = chunk_page(
        sections, page_url="https://e.com/p", page_title="P", max_chunk_chars=500
    )
    assert len(chunks) > 1
    assert all(len(c.content) <= 600 for c in chunks)


def test_cjk_sentences_split_without_spaces():
    text = "".join(f"这是第{i}个关于结合动力学的句子。" for i in range(80))
    assert " " not in text
    sections = (HtmlSection(2, "动力学", "dt", text),)
    chunks = chunk_page(
        sections, page_url="https://e.com/p", page_title="P", max_chunk_chars=120
    )
    assert len(chunks) > 1
    assert all(len(c.content) <= 130 for c in chunks)


def test_comma_fallback_splits_long_sentence():
    # A single sentence (no . boundary) that is too big: split on commas.
    text = "alpha, " + ", ".join(f"clause{i}" for i in range(200))
    sections = (HtmlSection(2, "C", "c", text),)
    chunks = chunk_page(
        sections, page_url="https://e.com/p", page_title="P", max_chunk_chars=300
    )
    assert len(chunks) > 1
    # A folded trailing part may slightly exceed max; that is acceptable.
    assert all(len(c.content) <= 320 for c in chunks)


def test_hard_split_unbroken_run_loses_no_data():
    run = "x" * 5000  # no sentence/clause boundaries at all
    sections = (HtmlSection(2, "R", "r", run),)
    chunks = chunk_page(
        sections, page_url="https://e.com/p", page_title="P", max_chunk_chars=400
    )
    assert len(chunks) > 1
    assert all(len(c.content) <= 400 for c in chunks)
    rejoined = "".join(c.content for c in chunks).replace(" ", "").replace("\n", "")
    assert rejoined == run


# -- code fences --------------------------------------------------------------


def test_code_fence_not_split_mid_fence():
    code = "```\n" + "\n".join(f"line_{i} = {i}" for i in range(5)) + "\n```"
    text = f"Intro paragraph.\n\n{code}\n\nOutro paragraph."
    sections = (HtmlSection(2, "Code", "code", text),)
    chunks = chunk_page(
        sections, page_url="https://e.com/p", page_title="P", max_chunk_chars=5000
    )
    joined = "\n\n".join(c.content for c in chunks)
    assert joined.count("```") % 2 == 0
    assert "line_0 = 0" in joined and "line_4 = 4" in joined


def test_oversized_fence_line_grouped_with_refencing():
    lines = [f"instruction number {i} does a thing" for i in range(60)]
    code = "```\n" + "\n".join(lines) + "\n```"
    sections = (HtmlSection(2, "Code", "code", code),)
    chunks = chunk_page(
        sections, page_url="https://e.com/p", page_title="P", max_chunk_chars=300
    )
    assert len(chunks) > 1
    for c in chunks:
        assert c.content.startswith("```")
        assert c.content.rstrip().endswith("```")
        assert c.content.count("```") == 2
    # No source line is lost.
    joined = "\n".join(c.content for c in chunks)
    assert "instruction number 0 does a thing" in joined
    assert "instruction number 59 does a thing" in joined


# -- tail folding -------------------------------------------------------------


def test_small_trailing_part_folded_no_loss():
    sentences = [
        f"Sentence {i} here is padded out to a decent length." for i in range(9)
    ]
    sentences.append("TINYTAIL.")
    text = " ".join(sentences)
    sections = (HtmlSection(2, "T", "t", text),)
    chunks = chunk_page(
        sections,
        page_url="https://e.com/p",
        page_title="P",
        max_chunk_chars=200,
        min_chunk_chars=40,
    )
    assert len(chunks) > 1
    # The tiny tail is not dropped: it lives inside the last emitted chunk.
    assert "TINYTAIL." in chunks[-1].content


# -- overlap ------------------------------------------------------------------


def test_overlap_repeats_bounded_tail_between_parts():
    text = " ".join(f"Sentence {i} about kinetics data." for i in range(60))
    sections = (HtmlSection(2, "O", "o", text),)
    chunks = chunk_page(
        sections,
        page_url="https://e.com/p",
        page_title="P",
        max_chunk_chars=300,
        overlap=60,
    )
    assert len(chunks) > 1
    # The start of the second chunk repeats the tail of the first.
    first_tail = chunks[0].content.split()[-1]
    assert first_tail in chunks[1].content.split()[:8]


def test_overlap_validation():
    with pytest.raises(ValueError):
        chunk_page(
            SECTIONS,
            page_url="https://e.com/p",
            page_title="P",
            overlap=-1,
        )
    with pytest.raises(ValueError):
        chunk_page(
            SECTIONS,
            page_url="https://e.com/p",
            page_title="P",
            max_chunk_chars=100,
            overlap=100,
        )


# -- short_policy -------------------------------------------------------------


def _small_after_big():
    return (
        HtmlSection(2, "Big", "big", "This section is comfortably above the minimum."),
        HtmlSection(2, "Tiny", "tiny", "hi"),
    )


def test_short_policy_drop():
    chunks = chunk_page(
        _small_after_big(),
        page_url="https://e.com/p",
        page_title="P",
        short_policy="drop",
    )
    assert [c.title for c in chunks] == ["Big"]


def test_short_policy_keep():
    chunks = chunk_page(
        _small_after_big(),
        page_url="https://e.com/p",
        page_title="P",
        short_policy="keep",
    )
    assert [c.title for c in chunks] == ["Big", "Tiny"]


def test_short_policy_merge_default():
    chunks = chunk_page(
        _small_after_big(),
        page_url="https://e.com/p",
        page_title="P",
    )
    assert [c.title for c in chunks] == ["Big"]
    assert "Tiny" in chunks[0].content
    assert "hi" in chunks[0].content


def test_short_policy_merge_no_previous_keeps_own_chunk():
    sections = (HtmlSection(2, "Tiny", "tiny", "hi"),)
    chunks = chunk_page(
        sections, page_url="https://e.com/p", page_title="P", short_policy="merge"
    )
    assert [c.title for c in chunks] == ["Tiny"]


def test_short_policy_validation():
    with pytest.raises(ValueError):
        chunk_page(
            SECTIONS,
            page_url="https://e.com/p",
            page_title="P",
            short_policy="nope",
        )


# -- length_fn ----------------------------------------------------------------


def test_length_fn_respected_for_max_and_min():
    text = " ".join(f"word{i}" for i in range(200))
    sections = (HtmlSection(2, "W", "w", text),)
    chunks = chunk_page(
        sections,
        page_url="https://e.com/p",
        page_title="P",
        max_chunk_chars=30,
        min_chunk_chars=5,
        length_fn=_words,
    )
    assert len(chunks) > 1
    assert all(_words(c.content) <= 30 for c in chunks)


def test_length_fn_min_governs_small_section():
    # 3 words < min of 10 words -> merged into the previous chunk (default).
    sections = (
        HtmlSection(2, "Big", "big", " ".join(f"w{i}" for i in range(40))),
        HtmlSection(2, "Small", "small", "one two three"),
    )
    chunks = chunk_page(
        sections,
        page_url="https://e.com/p",
        page_title="P",
        min_chunk_chars=10,
        length_fn=_words,
    )
    assert [c.title for c in chunks] == ["Big"]
    assert "one two three" in chunks[0].content


# -- id uniqueness ------------------------------------------------------------


def test_duplicate_headings_get_unique_ids():
    sections = (
        HtmlSection(2, "Examples", "", "First example body, long enough to be kept."),
        HtmlSection(2, "Examples", "", "Second example body, also above the minimum."),
    )
    chunks = chunk_page(sections, page_url="https://e.com/p", page_title="P")
    assert [c.id for c in chunks] == ["p-examples", "p-examples-2"]
    assert "Second example body" in chunks[1].content


def test_punctuation_heading_does_not_collide_with_level_zero():
    sections = (
        HtmlSection(0, "", "", "Pre-heading body long enough to be a chunk."),
        HtmlSection(2, "!!!", "", "Punct-heading body long enough to chunk."),
    )
    chunks = chunk_page(sections, page_url="https://e.com/p", page_title="P")
    ids = [c.id for c in chunks]
    assert len(chunks) == 2
    assert len(ids) == len(set(ids))


# -- overlap x fences / bounds ------------------------------------------------


def test_overlap_tail_never_reflows_code_fences():
    body = (
        "```\na = 1. b = 2.\nc = 3.\n```\n\n"
        "First prose sentence right here. Second prose sentence right here. "
        "Third prose sentence right here. Fourth prose sentence right here. "
        "Fifth prose sentence right here. Sixth prose sentence right here."
    )
    chunks = chunk_page(
        (HtmlSection(2, "H", "h", body),),
        page_url="https://e.com/p",
        page_title="P",
        max_chunk_chars=120,
        min_chunk_chars=5,
        overlap=40,
    )
    assert len(chunks) > 1
    for c in chunks:
        assert c.content.count("```") % 2 == 0
    # The code block survives verbatim, newlines intact.
    joined = "\n\n".join(c.content for c in chunks)
    assert "```\na = 1. b = 2.\nc = 3.\n```" in joined


def test_overlap_never_duplicates_whole_previous_chunk():
    text = " ".join(f"Sentence {i} about kinetics data." for i in range(60))
    chunks = chunk_page(
        (HtmlSection(2, "O", "o", text),),
        page_url="https://e.com/p",
        page_title="P",
        max_chunk_chars=300,
        overlap=200,
    )
    assert len(chunks) > 1
    for prev, cur in itertools.pairwise(chunks):
        assert prev.content not in cur.content
        assert len(cur.content) <= 300


# -- language-tagged / tilde fences -------------------------------------------


def test_language_tagged_fence_split_keeps_info_string():
    lines = "\n".join(f"code_line_number_{i} = {i}" for i in range(40))
    body = f"```python\n{lines}\n```"
    chunks = chunk_page(
        (HtmlSection(2, "C", "c", body),),
        page_url="https://e.com/p",
        page_title="P",
        max_chunk_chars=300,
    )
    assert len(chunks) > 1
    for c in chunks:
        assert c.content.startswith("```python\n")
        assert c.content.rstrip().endswith("```")
    joined = "\n".join(c.content for c in chunks)
    assert "code_line_number_0 = 0" in joined
    assert "code_line_number_39 = 39" in joined


def test_tilde_fence_is_atomic_and_not_sentence_split():
    body = "Intro sentence here.\n\n~~~\nkeep. this. verbatim.\nline two.\n~~~"
    chunks = chunk_page(
        (HtmlSection(2, "C", "c", body),),
        page_url="https://e.com/p",
        page_title="P",
        max_chunk_chars=5000,
        min_chunk_chars=1,
    )
    joined = "\n\n".join(c.content for c in chunks)
    assert "~~~\nkeep. this. verbatim.\nline two.\n~~~" in joined


# -- short_policy="merge" size bound ------------------------------------------


def test_merge_overflow_keeps_short_section_standalone():
    sections = (
        HtmlSection(2, "Big", "big", "x" * 95),
        HtmlSection(2, "Tiny", "tiny", "hi"),
    )
    chunks = chunk_page(
        sections,
        page_url="https://e.com/p",
        page_title="P",
        max_chunk_chars=100,
        min_chunk_chars=10,
        short_policy="merge",
    )
    assert [c.title for c in chunks] == ["Big", "Tiny"]
    assert all(len(c.content) <= 100 for c in chunks)
