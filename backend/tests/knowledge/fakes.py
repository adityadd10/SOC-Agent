"""Test doubles implementing knowledge's ports (domain/ports.py) — what makes
`IngestKnowledgeDocsUseCase` testable without a live Qdrant or a real BGE
model loaded, mirroring the fakes.py convention used across this codebase's
other application-layer tests.
"""

from __future__ import annotations

from soc_platform.knowledge.domain.models import DocumentChunk
from soc_platform.knowledge.domain.retrieval_models import RetrievedDocument


class FakeEmbeddingService:
    def __init__(self) -> None:
        self.calls: list[tuple[str, ...]] = []

    async def embed_batch(self, texts: tuple[str, ...]) -> tuple[tuple[float, ...], ...]:
        self.calls.append(texts)
        # A trivial, deterministic "embedding" — length-based — good enough
        # to prove chunks and vectors line up positionally without needing
        # real semantic content.
        return tuple((float(len(text)), 0.0, 0.0) for text in texts)


class FakeVectorStore:
    def __init__(self, search_results: tuple[RetrievedDocument, ...] = ()) -> None:
        self.ensured_collections: list[tuple[str, int]] = []
        self.upserts: list[tuple[str, tuple[DocumentChunk, ...], tuple]] = []
        self.search_calls: list[tuple[str, tuple[float, ...], dict | None, int]] = []
        self._search_results = search_results

    async def ensure_collection(self, collection: str, vector_size: int) -> None:
        self.ensured_collections.append((collection, vector_size))

    async def upsert_chunks(
        self,
        collection: str,
        chunks: tuple[DocumentChunk, ...],
        vectors: tuple[tuple[float, ...], ...],
    ) -> None:
        self.upserts.append((collection, chunks, vectors))

    async def search(
        self,
        collection: str,
        query_vector: tuple[float, ...],
        filters: dict | None,
        top_k: int,
    ) -> tuple[RetrievedDocument, ...]:
        self.search_calls.append((collection, query_vector, filters, top_k))
        return self._search_results
