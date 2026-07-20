import sys
import types

import pytest

from citechunk import Chunk
from citechunk.adapters import (
    chunk_to_langchain_document,
    chunk_to_llamaindex_node,
    record_to_langchain_document,
    record_to_llamaindex_node,
)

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

RECORD = {
    "id": "a",
    "content": "body text",
    "embed_text": "Docs › P › Title: body text",
    "title": "Title",
    "url": "https://e.com/p#a",
}


class _FakeDocument:
    """Stand-in for langchain_core.documents.Document capturing kwargs."""

    def __init__(self, *, id, page_content, metadata):
        self.id = id
        self.page_content = page_content
        self.metadata = metadata


class _FakeTextNode:
    """Stand-in for llama_index.core.schema.TextNode capturing kwargs."""

    def __init__(self, *, id_, text, metadata):
        self.id_ = id_
        self.text = text
        self.metadata = metadata


def _install_langchain(monkeypatch):
    core = types.ModuleType("langchain_core")
    documents = types.ModuleType("langchain_core.documents")
    documents.Document = _FakeDocument
    core.documents = documents
    monkeypatch.setitem(sys.modules, "langchain_core", core)
    monkeypatch.setitem(sys.modules, "langchain_core.documents", documents)


def _install_llamaindex(monkeypatch):
    root = types.ModuleType("llama_index")
    core = types.ModuleType("llama_index.core")
    schema = types.ModuleType("llama_index.core.schema")
    schema.TextNode = _FakeTextNode
    core.schema = schema
    root.core = core
    monkeypatch.setitem(sys.modules, "llama_index", root)
    monkeypatch.setitem(sys.modules, "llama_index.core", core)
    monkeypatch.setitem(sys.modules, "llama_index.core.schema", schema)


def test_record_to_langchain_document(monkeypatch):
    _install_langchain(monkeypatch)
    doc = record_to_langchain_document(RECORD)
    assert isinstance(doc, _FakeDocument)
    assert doc.id == "a"
    assert doc.page_content == "body text"
    assert "content" not in doc.metadata
    assert doc.metadata["title"] == "Title"
    assert doc.metadata["url"] == "https://e.com/p#a"
    assert doc.metadata["embed_text"] == "Docs › P › Title: body text"


def test_record_to_langchain_document_embed_text(monkeypatch):
    _install_langchain(monkeypatch)
    doc = record_to_langchain_document(RECORD, content_key="embed_text")
    assert doc.page_content == "Docs › P › Title: body text"
    assert "embed_text" not in doc.metadata
    assert doc.metadata["content"] == "body text"


def test_record_to_langchain_missing_dep(monkeypatch):
    monkeypatch.setitem(sys.modules, "langchain_core.documents", None)
    with pytest.raises(ImportError) as excinfo:
        record_to_langchain_document(RECORD)
    assert "pip install 'citechunk[langchain]'" in str(excinfo.value)


def test_record_to_llamaindex_node(monkeypatch):
    _install_llamaindex(monkeypatch)
    node = record_to_llamaindex_node(RECORD)
    assert isinstance(node, _FakeTextNode)
    assert node.id_ == "a"
    assert node.text == "body text"
    assert "content" not in node.metadata
    assert node.metadata["title"] == "Title"
    assert node.metadata["url"] == "https://e.com/p#a"
    assert node.metadata["embed_text"] == "Docs › P › Title: body text"


def test_record_to_llamaindex_node_embed_text(monkeypatch):
    _install_llamaindex(monkeypatch)
    node = record_to_llamaindex_node(RECORD, content_key="embed_text")
    assert node.text == "Docs › P › Title: body text"
    assert "embed_text" not in node.metadata
    assert node.metadata["content"] == "body text"


def test_record_to_llamaindex_missing_dep(monkeypatch):
    monkeypatch.setitem(sys.modules, "llama_index.core.schema", None)
    with pytest.raises(ImportError) as excinfo:
        record_to_llamaindex_node(RECORD)
    assert "pip install 'citechunk[llamaindex]'" in str(excinfo.value)


def test_chunk_to_langchain_document_merges_metadata(monkeypatch):
    _install_langchain(monkeypatch)
    doc = chunk_to_langchain_document(CHUNK, {"authority_tier": 4})
    assert doc.id == "a"
    assert doc.page_content == "body text"
    assert doc.metadata["authority_tier"] == 4
    assert doc.metadata["citation"] == "Docs › P › Title (e.com)"
    assert doc.metadata["breadcrumbs"] == ["Docs", "P", "Title"]
    assert "content" not in doc.metadata


def test_chunk_to_llamaindex_node_merges_metadata(monkeypatch):
    _install_llamaindex(monkeypatch)
    node = chunk_to_llamaindex_node(CHUNK, {"authority_tier": 4})
    assert node.id_ == "a"
    assert node.text == "body text"
    assert node.metadata["authority_tier"] == 4
    assert node.metadata["citation"] == "Docs › P › Title (e.com)"
    assert node.metadata["tags"] == ["docs", "title"]
    assert "content" not in node.metadata


def test_chunk_to_langchain_document_content_key(monkeypatch):
    _install_langchain(monkeypatch)
    doc = chunk_to_langchain_document(
        CHUNK, {"embed_text": "prefixed body"}, content_key="embed_text"
    )
    assert doc.page_content == "prefixed body"
    assert doc.metadata["content"] == "body text"
    assert "embed_text" not in doc.metadata
