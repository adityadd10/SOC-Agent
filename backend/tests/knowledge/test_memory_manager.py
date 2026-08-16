"""Unit tests for MemoryManagerService — pure orchestration, exercised with
fakes (tests/knowledge/{fakes,graph_fakes}.py), no live Qdrant/Neo4j/BGE
model required.
"""

from __future__ import annotations

from datetime import UTC, datetime

from soc_platform.knowledge.application.memory_manager import MemoryManagerService
from soc_platform.knowledge.domain.retrieval_models import (
    BlastRadiusNode,
    CampaignMatch,
    CollectionName,
    RetrievedDocument,
    StructuralSimilarityMatch,
)
from tests.knowledge.fakes import FakeEmbeddingService, FakeVectorStore
from tests.knowledge.graph_fakes import FakeGraphStore


class TestRetrieve:
    async def test_embeds_query_then_searches_the_named_collection(self) -> None:
        embeddings = FakeEmbeddingService()
        vector_store = FakeVectorStore()
        memory = MemoryManagerService(embeddings, vector_store, FakeGraphStore())

        await memory.retrieve("brute force attempts", CollectionName.KNOWLEDGE_DOCS.value)

        assert embeddings.calls == [("brute force attempts",)]
        collection, vector, _filters, _top_k = vector_store.search_calls[0]
        assert collection == "knowledge_docs"
        assert vector == (len("brute force attempts"), 0.0, 0.0)

    async def test_filters_and_top_k_are_passed_through_unchanged(self) -> None:
        vector_store = FakeVectorStore()
        memory = MemoryManagerService(FakeEmbeddingService(), vector_store, FakeGraphStore())

        await memory.retrieve("q", "knowledge_docs", filters={"doc_type": "playbook"}, top_k=3)

        _collection, _vector, filters, top_k = vector_store.search_calls[0]
        assert filters == {"doc_type": "playbook"}
        assert top_k == 3

    async def test_returns_whatever_the_vector_store_finds(self) -> None:
        expected = (
            RetrievedDocument(text="t", score=0.9, payload={"title": "X"}, source_ref="doc-1"),
        )
        vector_store = FakeVectorStore(search_results=expected)
        memory = MemoryManagerService(FakeEmbeddingService(), vector_store, FakeGraphStore())

        result = await memory.retrieve("q", "knowledge_docs")

        assert result == expected


class TestGraphQueries:
    async def test_blast_radius_delegates_to_graph_store(self) -> None:
        expected = (BlastRadiusNode(label="User", key="u1"),)
        graph_store = FakeGraphStore(blast_radius_results=expected)
        memory = MemoryManagerService(FakeEmbeddingService(), FakeVectorStore(), graph_store)

        result = await memory.blast_radius("asset-1")

        assert result == expected
        assert graph_store.blast_radius_calls == ["asset-1"]

    async def test_campaign_by_observable_delegates_to_graph_store(self) -> None:
        expected = (
            CampaignMatch(incident_id="i1", risk_score=80.0, created_at=datetime.now(UTC)),
        )
        graph_store = FakeGraphStore(campaign_results=expected)
        memory = MemoryManagerService(FakeEmbeddingService(), FakeVectorStore(), graph_store)

        result = await memory.campaign_by_observable("ip", "1.2.3.4")

        assert result == expected
        assert graph_store.campaign_calls == [("ip", "1.2.3.4")]

    async def test_structural_similarity_delegates_to_graph_store(self) -> None:
        expected = (
            StructuralSimilarityMatch(
                incident_id="i2", shared_techniques=("T1078",), overlap_count=1
            ),
        )
        graph_store = FakeGraphStore(similarity_results=expected)
        memory = MemoryManagerService(FakeEmbeddingService(), FakeVectorStore(), graph_store)

        result = await memory.structural_similarity("i1")

        assert result == expected
        assert graph_store.similarity_calls == ["i1"]
