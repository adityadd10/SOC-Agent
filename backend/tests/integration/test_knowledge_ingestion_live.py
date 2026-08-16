"""Requires the live M8 infra stack (Qdrant) — belongs in
tests/integration/, not beside knowledge's pure unit tests, per
docs/architecture/02-folder-structure.md §5.

Runs the *real* `IngestKnowledgeDocsUseCase` wired to the real
`BgeEmbeddingService` (an actual BGE model, loaded and run) and the real
`QdrantVectorStore` — then reads the point back directly via `qdrant_client`,
proving the whole live wire-up (collection creation, payload indexes,
384-dim cosine vectors), not just that the pure use case (see
tests/knowledge/test_ingest.py) orchestrates fakes correctly.

Slower than this codebase's other integration tests (loading a real
embedding model), so kept to the minimum documents needed to prove the path.
"""

from __future__ import annotations

import uuid

import pytest
from qdrant_client import AsyncQdrantClient

from soc_platform.knowledge.application.ingest import (
    KNOWLEDGE_DOCS_COLLECTION,
    VECTOR_SIZE,
    IngestKnowledgeDocsUseCase,
)
from soc_platform.knowledge.domain.models import DocType, SourceDocument
from soc_platform.knowledge.infrastructure.bge_embedding_service import BgeEmbeddingService
from soc_platform.knowledge.infrastructure.qdrant_adapter import QdrantVectorStore
from soc_platform.platform_core.config import get_settings


@pytest.mark.asyncio
async def test_real_ingestion_produces_a_retrievable_point_with_correct_payload() -> None:
    settings = get_settings()
    marker = str(uuid.uuid4())
    doc = SourceDocument(
        doc_id=f"test-doc-{marker}",
        doc_type=DocType.PLAYBOOK,
        title="Test Playbook",
        content=(
            "Repeated failed authentication attempts against a single account "
            "are a brute force indicator, MITRE technique T1110."
        ),
        mitre_techniques=("T1110",),
    )

    vector_store = QdrantVectorStore(settings.qdrant_url)
    try:
        use_case = IngestKnowledgeDocsUseCase(BgeEmbeddingService(), vector_store)
        result = await use_case.ingest((doc,))
    finally:
        await vector_store.close()

    assert result.documents == 1
    assert result.chunks == 1

    client = AsyncQdrantClient(url=settings.qdrant_url)
    try:
        collection_info = await client.get_collection(KNOWLEDGE_DOCS_COLLECTION)
        assert collection_info.config.params.vectors.size == VECTOR_SIZE

        found, _ = await client.scroll(
            collection_name=KNOWLEDGE_DOCS_COLLECTION,
            scroll_filter={"must": [{"key": "doc_id", "match": {"value": doc.doc_id}}]},
            with_vectors=True,
            limit=10,
        )
    finally:
        await client.close()

    assert len(found) == 1
    point = found[0]
    assert point.payload["doc_type"] == "playbook"
    assert point.payload["mitre_techniques"] == ["T1110"]
    assert point.payload["chunk_text"] == doc.content
    assert len(point.vector) == VECTOR_SIZE
