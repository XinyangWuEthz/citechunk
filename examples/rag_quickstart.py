"""End-to-end RAG quickstart: ingest → retrieve → *cite*.

Runs fully offline against the benchmark fixtures (a fictional "PhotonLab SDK"
docs site) and shows the whole point of citechunk: a retrieved chunk carries a
resolvable deep link and a breadcrumb citation, so the model can answer *and*
attribute.

Pipeline
--------
1. ``build_records`` over the local fixture HTML (no network) → citation-ready
   records, each with ``content``, ``citation``, ``url`` (deep link), and
   ``embed_text`` (citation-prefixed content, the field meant for embedding).
2. A tiny, self-contained BM25 index over ``embed_text``. If
   ``sentence_transformers`` is importable it is used instead — a drop-in dense
   retriever — but the script runs identically without it (stdlib only).
3. Two questions (one English, one Chinese) are answered by retrieving the top
   3 chunks and printing an answer scaffold: the grounding content plus the
   citation line and the deep link the model would cite.

Run:  .venv/bin/python examples/rag_quickstart.py
Deterministic; finishes in well under 10s.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from pathlib import Path

from citechunk import FetchedPage, Source, build_records, page_title

FIXTURE_DIR = Path(__file__).resolve().parent.parent / "benchmarks" / "fixtures"
BASE_URL = "https://docs.photonlab.example"

# Deterministic page order (matches the benchmark fixtures).
PAGE_STEMS = [
    "index",
    "installation",
    "api-reference",
    "configuration",
    "tutorial",
    "zh-guide",
    "theory",
    "sphinx-api",
]

QUESTIONS = [
    "How do I install photonlab in editable mode from source?",
    "如何设置采样率？",
]


# -- ingest -------------------------------------------------------------------


def load_records() -> list[dict[str, object]]:
    """Chunk every fixture page into citation-ready records (offline)."""
    pages: list[FetchedPage] = []
    for stem in PAGE_STEMS:
        html = (FIXTURE_DIR / f"{stem}.html").read_text(encoding="utf-8")
        url = f"{BASE_URL}/{stem}"
        pages.append(FetchedPage(url=url, title=page_title(html, url), html=html))
    source = Source(title="PhotonLab SDK", base_url=BASE_URL, id_prefix="pl-")
    return build_records(pages, source)


# -- retrieval: BM25 (stdlib), or sentence-transformers if available ----------

_TOKEN = re.compile(r"[a-z0-9_]+|[　-〿㐀-䶿一-鿿]")


def tokenize(text: str) -> list[str]:
    """Lowercase ASCII word runs plus every CJK character as its own token."""
    return _TOKEN.findall(text.lower())


class BM25Retriever:
    """A ~40-line Okapi BM25 index over the documents' ``embed_text``."""

    def __init__(self, docs: list[str], k1: float = 1.5, b: float = 0.75) -> None:
        self.k1, self.b = k1, b
        toks = [tokenize(d) for d in docs]
        self.tf = [Counter(t) for t in toks]
        self.doc_len = [len(t) for t in toks]
        self.avgdl = sum(self.doc_len) / len(toks) if toks else 0.0
        df: Counter[str] = Counter()
        for t in toks:
            df.update(set(t))
        n = len(toks)
        self.idf = {
            term: math.log(1.0 + (n - c + 0.5) / (c + 0.5)) for term, c in df.items()
        }

    def top_k(self, query: str, k: int) -> list[int]:
        q = tokenize(query)
        scores: list[float] = []
        for tf, dl in zip(self.tf, self.doc_len, strict=True):
            norm = self.k1 * (1.0 - self.b + self.b * dl / self.avgdl)
            s = 0.0
            for term in q:
                freq = tf.get(term, 0)
                if freq:
                    s += self.idf[term] * freq * (self.k1 + 1.0) / (freq + norm)
            scores.append(s)
        return sorted(range(len(scores)), key=lambda i: (-scores[i], i))[:k]


class DenseRetriever:
    """Optional dense retriever, used only if sentence-transformers is present.

    Deterministic (cosine over normalized embeddings, stable tie-break). This
    is the *swappable* step: the rest of the script is identical either way.
    """

    def __init__(self, docs: list[str]) -> None:
        from sentence_transformers import SentenceTransformer  # type: ignore

        self._model = SentenceTransformer("all-MiniLM-L6-v2")
        self._emb = self._model.encode(docs, normalize_embeddings=True)

    def top_k(self, query: str, k: int) -> list[int]:
        qv = self._model.encode([query], normalize_embeddings=True)[0]
        scores = [float(sum(a * b for a, b in zip(row, qv, strict=True)))
                  for row in self._emb]
        return sorted(range(len(scores)), key=lambda i: (-scores[i], i))[:k]


def build_retriever(records: list[dict[str, object]]) -> tuple[object, str]:
    """Prefer a dense retriever if available; fall back to stdlib BM25."""
    embed_texts = [str(r["embed_text"]) for r in records]
    try:
        return DenseRetriever(embed_texts), "sentence-transformers (all-MiniLM-L6-v2)"
    except Exception:
        return BM25Retriever(embed_texts), "BM25 (stdlib)"


# -- answer scaffold ----------------------------------------------------------


def answer(
    question: str,
    records: list[dict[str, object]],
    retriever: object,
    k: int = 3,
) -> None:
    top = retriever.top_k(question, k)  # type: ignore[attr-defined]
    best = records[top[0]]
    content = str(best["content"])
    snippet = content if len(content) <= 320 else content[:317].rstrip() + "…"

    print(f"Q: {question}")
    print("A (grounded in the top chunk; your LLM would generate prose here):")
    print(f"   {snippet}")
    print()
    print(f"   Source: {best['citation']}")
    print(f"   Cite:   {best['url']}")
    print()
    print(f"   Also retrieved (top {k}):")
    for rank, idx in enumerate(top, start=1):
        rec = records[idx]
        print(f"     {rank}. {rec['citation']}")
        print(f"        {rec['url']}")
    print("-" * 78)


def main() -> None:
    records = load_records()
    retriever, backend = build_retriever(records)
    print(f"Ingested {len(records)} citation-ready chunks from "
          f"{len(PAGE_STEMS)} pages.")
    print(f"Retriever: {backend}\n")
    print("=" * 78)
    for question in QUESTIONS:
        answer(question, records, retriever)


if __name__ == "__main__":
    main()
