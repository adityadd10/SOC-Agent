"""The ingestion use case: given a batch of `SourceDocument`s, chunk each,
embed every chunk in one batched call, and upsert everything into
`knowledge_docs`. Depends only on ports (`domain/ports.py`) — the
composition root (`interfaces/workers/ingest_knowledge_main.py`) wires the
real BGE embedding service and Qdrant adapter; tests wire fakes.
"""

from __future__ import annotations

from dataclasses import dataclass

from soc_platform.knowledge.domain.chunking import chunk_text
from soc_platform.knowledge.domain.models import DocumentChunk, SourceDocument
from soc_platform.knowledge.domain.ports import EmbeddingService, VectorStore

KNOWLEDGE_DOCS_COLLECTION = "knowledge_docs"
VECTOR_SIZE = 384  # bge-small-en-v1.5


@dataclass(frozen=True, slots=True)
class IngestResult:
    documents: int
    chunks: int


class IngestKnowledgeDocsUseCase:
    def __init__(self, embedding_service: EmbeddingService, vector_store: VectorStore) -> None:
        self._embeddings = embedding_service
        self._vector_store = vector_store

    async def ingest(self, documents: tuple[SourceDocument, ...]) -> IngestResult:
        await self._vector_store.ensure_collection(KNOWLEDGE_DOCS_COLLECTION, VECTOR_SIZE)

        chunks: list[DocumentChunk] = []
        for document in documents:
            for index, text in enumerate(chunk_text(document.content)):
                chunks.append(
                    DocumentChunk(
                        doc_id=document.doc_id,
                        doc_type=document.doc_type,
                        title=document.title,
                        chunk_index=index,
                        chunk_text=text,
                        source_ref=document.doc_id,
                        mitre_techniques=document.mitre_techniques,
                        is_active=document.is_active,
                        version=document.version,
                    )
                )

        if not chunks:
            return IngestResult(documents=len(documents), chunks=0)

        vectors = await self._embeddings.embed_batch(tuple(c.chunk_text for c in chunks))
        await self._vector_store.upsert_chunks(KNOWLEDGE_DOCS_COLLECTION, tuple(chunks), vectors)

        return IngestResult(documents=len(documents), chunks=len(chunks))
