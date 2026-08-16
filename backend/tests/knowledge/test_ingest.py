"""Unit tests for IngestKnowledgeDocsUseCase — pure orchestration, exercised
with fakes (tests/knowledge/fakes.py), no live Qdrant or BGE model required.
"""

from __future__ import annotations

from soc_platform.knowledge.application.ingest import (
    KNOWLEDGE_DOCS_COLLECTION,
    VECTOR_SIZE,
    IngestKnowledgeDocsUseCase,
)
from soc_platform.knowledge.domain.models import DocType, SourceDocument
from tests.knowledge.fakes import FakeEmbeddingService, FakeVectorStore


def _doc(word_count: int, **overrides) -> SourceDocument:
    defaults = dict(
        doc_id="doc-1",
        doc_type=DocType.PLAYBOOK,
        title="Title",
        content=" ".join(f"w{i}" for i in range(word_count)),
    )
    defaults.update(overrides)
    return SourceDocument(**defaults)


class TestIngestKnowledgeDocsUseCase:
    async def test_ensures_the_collection_before_upserting(self) -> None:
        vector_store = FakeVectorStore()
        use_case = IngestKnowledgeDocsUseCase(FakeEmbeddingService(), vector_store)

        await use_case.ingest((_doc(100),))

        assert vector_store.ensured_collections == [(KNOWLEDGE_DOCS_COLLECTION, VECTOR_SIZE)]

    async def test_single_short_document_produces_one_chunk(self) -> None:
        embeddings = FakeEmbeddingService()
        vector_store = FakeVectorStore()
        use_case = IngestKnowledgeDocsUseCase(embeddings, vector_store)

        result = await use_case.ingest((_doc(100),))

        assert result.documents == 1
        assert result.chunks == 1
        assert len(vector_store.upserts) == 1

    async def test_long_document_produces_multiple_chunks(self) -> None:
        embeddings = FakeEmbeddingService()
        vector_store = FakeVectorStore()
        use_case = IngestKnowledgeDocsUseCase(embeddings, vector_store)

        result = await use_case.ingest((_doc(1000),))

        assert result.chunks > 1

    async def test_chunks_and_vectors_are_embedded_in_one_batched_call(self) -> None:
        embeddings = FakeEmbeddingService()
        vector_store = FakeVectorStore()
        use_case = IngestKnowledgeDocsUseCase(embeddings, vector_store)

        await use_case.ingest((_doc(1000, doc_id="a"), _doc(1000, doc_id="b")))

        assert len(embeddings.calls) == 1  # one batch across both documents' chunks

    async def test_chunks_and_vectors_line_up_positionally(self) -> None:
        vector_store = FakeVectorStore()
        use_case = IngestKnowledgeDocsUseCase(FakeEmbeddingService(), vector_store)

        await use_case.ingest((_doc(1000),))

        _collection, chunks, vectors = vector_store.upserts[0]
        assert len(chunks) == len(vectors)
        for chunk, vector in zip(chunks, vectors, strict=True):
            assert vector[0] == float(len(chunk.chunk_text))

    async def test_no_documents_still_ensures_collection_but_upserts_nothing(self) -> None:
        vector_store = FakeVectorStore()
        use_case = IngestKnowledgeDocsUseCase(FakeEmbeddingService(), vector_store)

        result = await use_case.ingest(())

        assert result == type(result)(documents=0, chunks=0)
        assert vector_store.upserts == []

    async def test_chunk_metadata_is_carried_through_from_the_source_document(self) -> None:
        vector_store = FakeVectorStore()
        use_case = IngestKnowledgeDocsUseCase(FakeEmbeddingService(), vector_store)
        doc = _doc(
            100,
            doc_id="playbook-x",
            mitre_techniques=("T1078", "T1110"),
            version=3,
            is_active=False,
        )

        await use_case.ingest((doc,))

        _collection, chunks, _vectors = vector_store.upserts[0]
        chunk = chunks[0]
        assert chunk.source_ref == "playbook-x"
        assert chunk.mitre_techniques == ("T1078", "T1110")
        assert chunk.version == 3
        assert chunk.is_active is False
