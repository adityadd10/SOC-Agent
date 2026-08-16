"""Ports onto Qdrant: `EmbeddingService` and `VectorStore`'s write side
(`ensure_collection`/`upsert_chunks`) are Module M21's ingestion path;
`VectorStore.search` is Module M23's retrieval path, added once the Memory
Manager exists to expose it to agents per
docs/architecture/06-qdrant-design.md §6. Implemented only in
`knowledge/infrastructure/` — the one place in this codebase allowed to
import `qdrant_client` (docs/architecture/02-folder-structure.md §3).
"""

from __future__ import annotations

from typing import Protocol

from soc_platform.knowledge.domain.models import DocumentChunk
from soc_platform.knowledge.domain.retrieval_models import RetrievedDocument


class EmbeddingService(Protocol):
    async def embed_batch(self, texts: tuple[str, ...]) -> tuple[tuple[float, ...], ...]:
        """One call for every chunk across every document being ingested,
        not one call per chunk — batched inference is materially faster for
        a self-hosted model (`infrastructure/bge_embedding_service.py`) and
        costs nothing extra to express at the port level.
        """
        ...


class VectorStore(Protocol):
    async def ensure_collection(self, collection: str, vector_size: int) -> None:
        """Idempotent — creates the collection and its payload indexes
        (docs/architecture/06-qdrant-design.md §5: `doc_type`,
        `mitre_techniques`) if they don't already exist. Safe to call on
        every ingestion run.
        """
        ...

    async def upsert_chunks(
        self,
        collection: str,
        chunks: tuple[DocumentChunk, ...],
        vectors: tuple[tuple[float, ...], ...],
    ) -> None:
        """`chunks[i]` and `vectors[i]` correspond positionally — kept as
        two parallel sequences rather than a single "chunk with vector
        attached" type, since a `DocumentChunk` is meaningful (and testable)
        with no vector at all, and forcing every caller to carry a vector
        alongside it would leak an infrastructure concern into `domain/`.
        """
        ...

    async def search(
        self,
        collection: str,
        query_vector: tuple[float, ...],
        filters: dict | None,
        top_k: int,
    ) -> tuple[RetrievedDocument, ...]:
        """The other half of `retrieve()` (M6 §6) — `MemoryManagerService`
        (application/memory_manager.py) embeds the query text and passes
        the resulting vector here; this port never sees raw text, keeping
        embedding a strictly application-layer concern the same way
        ingestion already does.
        """
        ...
