from citechunk import Chunk, chunk_to_record

CHUNK = Chunk(
    id="a",
    title="Title",
    url="https://e.com/p#a",
    citation="Docs › P › Title (e.com)",
    breadcrumbs=("Docs", "P", "Title"),
    parent_title="P",
    parent_url="https://e.com/p",
    tags=("docs", "title"),
    content="body text",
)


def test_record_core_shape():
    record = chunk_to_record(CHUNK)
    assert set(record) == {
        "id",
        "title",
        "url",
        "citation",
        "breadcrumbs",
        "parent_title",
        "parent_url",
        "tags",
        "content",
        "embed_text",
    }
    assert record["breadcrumbs"] == ["Docs", "P", "Title"]
    assert record["tags"] == ["docs", "title"]


def test_record_embed_text_is_citation_then_content():
    record = chunk_to_record(CHUNK)
    assert record["embed_text"] == "Docs › P › Title (e.com)\n\nbody text"


def test_record_merges_metadata():
    record = chunk_to_record(
        CHUNK, {"source_type": "external_reference", "authority_tier": 4}
    )
    assert record["source_type"] == "external_reference"
    assert record["authority_tier"] == 4
    assert record["id"] == "a"


def test_metadata_can_override_embed_text():
    record = chunk_to_record(CHUNK, {"embed_text": "custom"})
    assert record["embed_text"] == "custom"
