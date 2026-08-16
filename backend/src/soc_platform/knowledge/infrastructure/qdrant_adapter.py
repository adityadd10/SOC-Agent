"""The only concrete `VectorStore` (domain/ports.py) in v1, and the only
module in this codebase permitted to import `qdrant_client`
(docs/architecture/02-folder-structure.md §3's Memory Manager gateway rule).

Payload indexes on `doc_type` and `mitre_techniques` per
docs/architecture/06-qdrant-design.md §5 — created here, in
`ensure_collection()`, not left to be added ad hoc later, since filtered
search degrades to a full scan without them even at v1's modest volume.
"""

from __future__ import annotations

from qdrant_client import AsyncQdrantClient, models

from soc_platform.knowledge.domain.models import DocumentChunk
from soc_platform.knowledge.domain.retrieval_models import RetrievedDocument

_INDEXED_PAYLOAD_FIELDS = ("doc_type", "mitre_techniques")


class QdrantVectorStore:
    def __init__(self, url: str) -> None:
        self._client = AsyncQdrantClient(url=url)

    async def ensure_collection(self, collection: str, vector_size: int) -> None:
        exists = await self._client.collection_exists(collection)
        if not exists:
            await self._client.create_collection(
                collection_name=collection,
                vectors_config=models.VectorParams(
                    size=vector_size, distance=models.Distance.COSINE
                ),
            )
        for field_name in _INDEXED_PAYLOAD_FIELDS:
            # create_payload_index is itself idempotent — Qdrant no-ops on
            # an index that already exists rather than erroring, so this
            # loop is safe to run on every ingestion call, not just the
            # collection's first-ever creation.
            await self._client.create_payload_index(
                collection_name=collection,
                field_name=field_name,
                field_schema=models.PayloadSchemaType.KEYWORD,
            )

    async def upsert_chunks(
        self,
        collection: str,
        chunks: tuple[DocumentChunk, ...],
        vectors: tuple[tuple[float, ...], ...],
    ) -> None:
        if len(chunks) != len(vectors):
            raise ValueError(
                f"chunks ({len(chunks)}) and vectors ({len(vectors)}) must be the same length"
            )
        points = [
            models.PointStruct(id=chunk.point_id(), vector=list(vector), payload=chunk.payload())
            for chunk, vector in zip(chunks, vectors, strict=True)
        ]
        await self._client.upsert(collection_name=collection, points=points)

    async def search(
        self,
        collection: str,
        query_vector: tuple[float, ...],
        filters: dict | None,
        top_k: int,
    ) -> tuple[RetrievedDocument, ...]:
        query_filter = None
        if filters:
            # Equality match per field — for a keyword-array field like
            # `mitre_techniques` (docs/architecture/06-qdrant-design.md §3),
            # Qdrant's MatchValue against an array means "array contains
            # this value," which is exactly the intended filter semantics
            # (e.g. {"mitre_techniques": "T1078"} -> only chunks tagged
            # with that technique).
            query_filter = models.Filter(
                must=[
                    models.FieldCondition(key=key, match=models.MatchValue(value=value))
                    for key, value in filters.items()
                ]
            )

        result = await self._client.query_points(
            collection_name=collection,
            query=list(query_vector),
            query_filter=query_filter,
            limit=top_k,
            with_payload=True,
        )
        return tuple(
            RetrievedDocument(
                text=point.payload.get("chunk_text", ""),
                score=point.score,
                payload=point.payload,
                source_ref=point.payload.get("source_ref", ""),
            )
            for point in result.points
        )

    async def close(self) -> None:
        await self._client.close()
