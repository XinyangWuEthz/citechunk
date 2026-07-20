"""Adapters from citechunk records/chunks to LangChain and LlamaIndex objects.

citechunk has zero runtime dependencies: this module imports only the standard
library and :mod:`citechunk` at the top level. The third-party imports are
performed lazily *inside* each function, so importing this module never requires
LangChain or LlamaIndex. A missing dependency raises :class:`ImportError` with
the exact ``pip install`` hint.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .chunker import Chunk
from .records import chunk_to_record

_LANGCHAIN_HINT = (
    "langchain-core is required for LangChain adapters — "
    "install with: pip install 'citechunk[langchain]'"
)
_LLAMAINDEX_HINT = (
    "llama-index-core is required for LlamaIndex adapters — "
    "install with: pip install 'citechunk[llamaindex]'"
)


def record_to_langchain_document(
    record: Mapping[str, object], *, content_key: str = "content"
) -> Any:
    """Build a ``langchain_core.documents.Document`` from a record.

    The value at ``content_key`` becomes ``page_content``; ``record["id"]``
    becomes the document ``id``; every remaining key becomes ``metadata``.

    Tip: pass ``content_key="embed_text"`` to embed the citation-prefixed text
    while keeping the plain ``content`` available in ``metadata``.

    :returns: a ``langchain_core.documents.Document``.
    :raises ImportError: if ``langchain-core`` is not installed.
    """
    try:
        from langchain_core.documents import Document
    except ImportError as exc:
        raise ImportError(_LANGCHAIN_HINT) from exc
    metadata = {k: v for k, v in record.items() if k != content_key}
    return Document(
        id=str(record["id"]),
        page_content=str(record[content_key]),
        metadata=metadata,
    )


def chunk_to_langchain_document(
    chunk: Chunk,
    metadata: Mapping[str, object] | None = None,
    *,
    content_key: str = "content",
) -> Any:
    """Convert a :class:`~citechunk.chunker.Chunk` to a LangChain ``Document``.

    ``metadata`` is merged into the record via
    :func:`~citechunk.records.chunk_to_record` before conversion.

    :returns: a ``langchain_core.documents.Document``.
    :raises ImportError: if ``langchain-core`` is not installed.
    """
    record = chunk_to_record(chunk, metadata)
    return record_to_langchain_document(record, content_key=content_key)


def record_to_llamaindex_node(
    record: Mapping[str, object], *, content_key: str = "content"
) -> Any:
    """Build a ``llama_index.core.schema.TextNode`` from a record.

    The value at ``content_key`` becomes ``text``; ``record["id"]`` becomes
    ``id_``; every remaining key becomes ``metadata``.

    Tip: pass ``content_key="embed_text"`` to embed the citation-prefixed text
    while keeping the plain ``content`` available in ``metadata``.

    :returns: a ``llama_index.core.schema.TextNode``.
    :raises ImportError: if ``llama-index-core`` is not installed.
    """
    try:
        from llama_index.core.schema import TextNode
    except ImportError as exc:
        raise ImportError(_LLAMAINDEX_HINT) from exc
    metadata = {k: v for k, v in record.items() if k != content_key}
    return TextNode(
        id_=str(record["id"]),
        text=str(record[content_key]),
        metadata=metadata,
    )


def chunk_to_llamaindex_node(
    chunk: Chunk,
    metadata: Mapping[str, object] | None = None,
    *,
    content_key: str = "content",
) -> Any:
    """Convert a :class:`~citechunk.chunker.Chunk` to a LlamaIndex ``TextNode``.

    ``metadata`` is merged into the record via
    :func:`~citechunk.records.chunk_to_record` before conversion.

    :returns: a ``llama_index.core.schema.TextNode``.
    :raises ImportError: if ``llama-index-core`` is not installed.
    """
    record = chunk_to_record(chunk, metadata)
    return record_to_llamaindex_node(record, content_key=content_key)
