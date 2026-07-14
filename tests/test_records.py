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
    }
    assert record["breadcrumbs"] == ["Docs", "P", "Title"]
    assert record["tags"] == ["docs", "title"]


def test_record_merges_metadata():
    record = chunk_to_record(
        CHUNK, {"source_type": "external_reference", "authority_tier": 4}
    )
    assert record["source_type"] == "external_reference"
    assert record["authority_tier"] == 4
    assert record["id"] == "a"
