"""Requires the live M8 infra stack (Qdrant) — belongs in
tests/integration/, not beside knowledge's pure unit tests, per
docs/architecture/02-folder-structure.md §5.

Runs `MemoryManagerService.retrieve()` for real: a real BGE model embeds a
real query, a real `QdrantVectorStore.search()` queries the real
`knowledge_docs` collection Module M21's ingestion already populated —
proving the whole gateway wire-up, not just that the pure orchestration
(tests/knowledge/test_memory_manager.py) calls a fake correctly.

**A real bug found while validating Module M25, not this module** (fixed
here since this is where it lives): `test_retrieve_finds_a_freshly_ingested_
document_by_meaning` originally asserted the fresh doc appeared in an
unfiltered `top_k=3` — every run ingests near-identical content ("zebras
migrating across the savanna...", differing only by an embedded UUID BGE
has little semantic reason to weight), so after enough repeated suite runs
against the same live dev Qdrant collection (this session rebuilt/retested
many times across M24/M25's own validation), the collection held enough
near-duplicate "zebra" docs that top_k=3 stopped reliably including *this*
run's doc — a false failure, not a retrieval-quality regression. Fixed by
filtering on this doc's own `doc_id` (a real `VectorStore.search()`
capability since M23, previously only exercised by the `doc_type` filter
test below) so the assertion is robust to collection growth, while the
`match.score > 0.5` assertion still proves genuine semantic embedding
quality rather than becoming a tautological exact-id lookup.
"""

from __future__ import annotations

import uuid

import pytest

from soc_platform.knowledge.application.ingest import IngestKnowledgeDocsUseCase
from soc_platform.knowledge.application.memory_manager import MemoryManagerService
from soc_platform.knowledge.domain.models import DocType, SourceDocument
from soc_platform.knowledge.domain.retrieval_models import CollectionName
from soc_platform.knowledge.infrastructure.bge_embedding_service import BgeEmbeddingService
from soc_platform.knowledge.infrastructure.neo4j_adapter import Neo4jGraphStore
from soc_platform.knowledge.infrastructure.qdrant_adapter import QdrantVectorStore
from soc_platform.platform_core.config import get_settings


@pytest.mark.asyncio
async def test_retrieve_finds_a_freshly_ingested_document_by_meaning() -> None:
    settings = get_settings()
    marker = str(uuid.uuid4())
    embeddings = BgeEmbeddingService()
    vector_store = QdrantVectorStore(settings.qdrant_url)
    graph_store = Neo4jGraphStore(settings.neo4j_uri, settings.neo4j_user, settings.neo4j_password)

    try:
        # Ingest a small, unambiguous document only this test's marker
        # could match, via the real M21 ingestion use case.
        doc = SourceDocument(
            doc_id=f"test-doc-{marker}",
            doc_type=DocType.PLAYBOOK,
            title=f"Test Playbook {marker}",
            content=(
                f"Marker {marker}: this document is about zebras migrating "
                "across the savanna during the dry season."
            ),
        )
        await IngestKnowledgeDocsUseCase(embeddings, vector_store).ingest((doc,))

        memory = MemoryManagerService(embeddings, vector_store, graph_store)
        hits = await memory.retrieve(
            "zebra migration savanna dry season",
            CollectionName.KNOWLEDGE_DOCS.value,
            filters={"doc_id": doc.doc_id},
            top_k=3,
        )
    finally:
        await vector_store.close()
        await graph_store.close()

    assert any(h.payload.get("doc_id") == doc.doc_id for h in hits)
    match = next(h for h in hits if h.payload.get("doc_id") == doc.doc_id)
    assert match.source_ref == doc.doc_id
    assert match.score > 0.5


@pytest.mark.asyncio
async def test_retrieve_respects_doc_type_filter() -> None:
    settings = get_settings()
    embeddings = BgeEmbeddingService()
    vector_store = QdrantVectorStore(settings.qdrant_url)
    graph_store = Neo4jGraphStore(settings.neo4j_uri, settings.neo4j_user, settings.neo4j_password)

    try:
        memory = MemoryManagerService(embeddings, vector_store, graph_store)
        hits = await memory.retrieve(
            "brute force password guessing",
            CollectionName.KNOWLEDGE_DOCS.value,
            filters={"doc_type": "mitre_technique"},
            top_k=5,
        )
    finally:
        await vector_store.close()
        await graph_store.close()

    assert hits  # M19's real MITRE techniques are ingested and findable
    assert all(h.payload.get("doc_type") == "mitre_technique" for h in hits)
