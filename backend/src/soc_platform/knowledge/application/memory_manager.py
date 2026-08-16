"""`MemoryManagerService` — the sole retrieval gateway for agents
(docs/architecture/01-system-architecture.md §5, CLAUDE.md's "Agents never
access Qdrant or Neo4j directly. All memory/knowledge access goes through
the Memory Manager service"). Module M24's agents will depend on this
class's Protocol-shaped surface exclusively — never on `VectorStore` or
`GraphStore` directly, and never on `qdrant_client`/`neo4j` at all.

Depends only on ports (`domain/ports.py`, `domain/graph_ports.py`); the
composition root (`interfaces/workers/demo_retrieve_main.py` for now,
Module M24's agent graph later) wires the real `QdrantVectorStore` +
`Neo4jGraphStore` + `BgeEmbeddingService`; tests wire fakes.
"""

from __future__ import annotations

from soc_platform.knowledge.domain.graph_ports import GraphStore
from soc_platform.knowledge.domain.ports import EmbeddingService, VectorStore
from soc_platform.knowledge.domain.retrieval_models import (
    BlastRadiusNode,
    CampaignMatch,
    RetrievedDocument,
    StructuralSimilarityMatch,
)


class MemoryManagerService:
    def __init__(
        self,
        embedding_service: EmbeddingService,
        vector_store: VectorStore,
        graph_store: GraphStore,
    ) -> None:
        self._embeddings = embedding_service
        self._vectors = vector_store
        self._graph = graph_store

    async def retrieve(
        self,
        query: str,
        collection: str,
        filters: dict | None = None,
        top_k: int = 5,
    ) -> tuple[RetrievedDocument, ...]:
        """docs/architecture/06-qdrant-design.md §6's exact contract —
        embeds `query` with the same model chunks were embedded with, then
        searches `collection`. One typed method, two collection names,
        filters passed through as-is: narrow enough that a caller literally
        cannot express a query Qdrant wasn't meant to answer.
        """
        (query_vector,) = await self._embeddings.embed_batch((query,))
        return await self._vectors.search(collection, query_vector, filters, top_k)

    async def blast_radius(self, asset_id: str) -> tuple[BlastRadiusNode, ...]:
        return await self._graph.blast_radius(asset_id)

    async def campaign_by_observable(
        self, observable_type: str, value: str
    ) -> tuple[CampaignMatch, ...]:
        return await self._graph.campaign_by_observable(observable_type, value)

    async def structural_similarity(
        self, incident_id: str
    ) -> tuple[StructuralSimilarityMatch, ...]:
        return await self._graph.structural_similarity(incident_id)
