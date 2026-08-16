from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from app.guardrails import filter_trusted_retrieval_hits, is_blocked_citation
from app.db import chunks, database, documents
from app.services.embeddings import get_embedding_provider


STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "but", "by", "can", "do",
    "for", "from", "has", "have", "i", "if", "in", "is", "it", "me",
    "my", "no", "not", "of", "on", "or", "our", "please", "the", "this",
    "to", "was", "with", "you", "your",
}


def tokenize(text: str) -> set[str]:
    return {
        token
        for token in re.findall(r"[a-z0-9_]+", text.lower())
        if token not in STOPWORDS and len(token) > 2
    }


def score(query_tokens: set[str], text: str) -> int:
    return len(query_tokens & tokenize(text))


def build_snippet(text: str, limit: int = 240) -> str:
    cleaned = " ".join(text.split())
    if len(cleaned) <= limit:
        return cleaned
    return f"{cleaned[: limit - 3].rstrip()}..."


@dataclass
class RetrievalHit:
    doc_id: str
    citation_id: str
    chunk_id: str | None
    title: str | None
    score: float
    snippet: str
    retrieval_method: str = "keyword"

    def as_dict(self) -> dict:
        return {
            "doc_id": self.doc_id,
            "citation_id": self.citation_id,
            "chunk_id": self.chunk_id,
            "title": self.title,
            "score": self.score,
            "snippet": self.snippet,
            "retrieval_method": self.retrieval_method,
        }


class PineconeRetriever:
    """Optional Pinecone retriever scaffold. Disabled by default until configured."""

    def __init__(self):
        self.enabled = os.environ.get("USE_PINECONE", "false").strip().lower() == "true"
        self.index_name = os.environ.get("PINECONE_INDEX_NAME") or os.environ.get("PINECONE_ENV")
        self.api_key = os.environ.get("PINECONE_API_KEY")
        self._client = None
        self._index = None

        if not (self.enabled and self.api_key and self.index_name):
            self.enabled = False
            return

        try:
            from pinecone import Pinecone
        except Exception:
            self.enabled = False
            return

        self._client = Pinecone(api_key=self.api_key)
        try:
            self._index = self._client.Index(self.index_name)
        except Exception:
            self.enabled = False
            self._index = None

    def query(self, query_text: str, top_k: int = 5) -> list[RetrievalHit]:
        if not self.enabled or self._index is None:
            return []

        embedding = get_embedding_provider().embed_text(query_text)
        response = self._index.query(vector=embedding, top_k=top_k, include_metadata=True)
        hits: list[RetrievalHit] = []
        for match in getattr(response, "matches", []) or []:
            metadata = getattr(match, "metadata", {}) or {}
            doc_id = metadata.get("doc_id") or metadata.get("source_doc_id") or "UNKNOWN"
            hits.append(
                RetrievalHit(
                    doc_id=doc_id,
                    citation_id=doc_id,
                    chunk_id=metadata.get("chunk_id"),
                    title=metadata.get("title"),
                    score=float(getattr(match, "score", 0.0)),
                    snippet=metadata.get("snippet") or metadata.get("text") or "",
                    retrieval_method="vector",
                )
            )
        return hits


async def _load_corpus() -> tuple[dict, list[dict]]:
    document_rows = await database.fetch_all(documents.select())
    chunk_rows = await database.fetch_all(chunks.select())
    docs_by_id = {row["doc_id"]: dict(row) for row in document_rows}
    return docs_by_id, [dict(row) for row in chunk_rows]


async def keyword_search(query_text: str, top_k: int = 5) -> list[RetrievalHit]:
    docs_by_id, chunk_rows = await _load_corpus()
    query_tokens = tokenize(query_text)
    hits: list[RetrievalHit] = []

    for chunk_row in chunk_rows:
        doc_row = docs_by_id.get(chunk_row["doc_id"], {})
        citation_id = chunk_row["doc_id"]
        if is_blocked_citation(citation_id):
            continue

        combined_text = f"{doc_row.get('doc_id', '')} {doc_row.get('title', '')} {chunk_row.get('text', '')}"
        token_score = score(query_tokens, combined_text)
        if token_score <= 0:
            continue

        title_bonus = 1 if any(token in tokenize(doc_row.get("title", "")) for token in query_tokens) else 0
        hits.append(
            RetrievalHit(
                doc_id=chunk_row["doc_id"],
                citation_id=chunk_row["doc_id"],
                chunk_id=chunk_row.get("chunk_id"),
                title=doc_row.get("title"),
                score=float(token_score + title_bonus),
                snippet=build_snippet(chunk_row.get("text", "")),
                retrieval_method="keyword",
            )
        )

    hits.sort(key=lambda hit: (-hit.score, hit.citation_id, hit.chunk_id or ""))
    return hits[:top_k]


async def retrieve_chunks(query_text: str, top_k: int = 5) -> list[dict]:
    """Hybrid retrieval entry point used by Phase 2 and later chain orchestration."""
    pinecone_hits = PineconeRetriever().query(query_text, top_k=top_k)
    if pinecone_hits:
        hits = [hit.as_dict() for hit in pinecone_hits]
        return filter_trusted_retrieval_hits(hits)[:top_k]

    keyword_hits = await keyword_search(query_text, top_k=top_k)
    return [hit.as_dict() for hit in keyword_hits]


async def build_retrieval_context(query_text: str, top_k: int = 5) -> dict:
    hits = await retrieve_chunks(query_text, top_k=top_k)
    context_lines = []
    for hit in hits:
        context_lines.append(
            f"[{hit['citation_id']}] {hit.get('title') or hit['doc_id']} :: {hit['snippet']}"
        )
    return {
        "query": query_text,
        "hits": hits,
        "context": "\n".join(context_lines),
    }
