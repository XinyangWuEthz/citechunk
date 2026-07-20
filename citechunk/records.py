"""Serialize a :class:`~citechunk.chunker.Chunk` to a plain JSON record."""

from __future__ import annotations

from collections.abc import Mapping

from .chunker import Chunk


def chunk_to_record(
    chunk: Chunk, metadata: Mapping[str, object] | None = None
) -> dict[str, object]:
    """Return a JSON-serializable dict for ``chunk``.

    ``embed_text`` is a Contextual-Retrieval-style string (``citation`` + blank
    line + ``content``) that a caller can feed straight to an embedder so the
    vector carries its own provenance. Any keys in ``metadata`` are merged in
    (they win — the core fields are always present, but ``metadata`` may
    override any of them, including ``embed_text``), letting a caller attach
    arbitrary fields such as ``source_type`` or ``authority_tier`` without
    changing this schema.
    """
    record: dict[str, object] = {
        "id": chunk.id,
        "title": chunk.title,
        "url": chunk.url,
        "citation": chunk.citation,
        "breadcrumbs": list(chunk.breadcrumbs),
        "parent_title": chunk.parent_title,
        "parent_url": chunk.parent_url,
        "tags": list(chunk.tags),
        "content": chunk.content,
        "embed_text": f"{chunk.citation}\n\n{chunk.content}",
    }
    if metadata:
        record.update(metadata)
    return record
