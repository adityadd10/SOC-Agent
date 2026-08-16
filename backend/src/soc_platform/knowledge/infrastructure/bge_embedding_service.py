"""The only concrete `EmbeddingService` (domain/ports.py) in v1: BGE
(`bge-small-en-v1.5`, 384-dim), self-hosted via `sentence-transformers`, per
docs/architecture/06-qdrant-design.md §1's decision — offline, no
GOOGLE_API_KEY dependency (still not provided as of this module), no shared
rate limit with Gemma's own quota once agents exist.

`sentence-transformers` is sync, CPU-bound work — run via `asyncio.to_thread`
so it doesn't block the event loop the rest of this async codebase depends
on, not because the model itself is async-aware (it isn't).
"""

from __future__ import annotations

import asyncio

from sentence_transformers import SentenceTransformer

MODEL_NAME = "BAAI/bge-small-en-v1.5"


class BgeEmbeddingService:
    def __init__(self) -> None:
        self._model = SentenceTransformer(MODEL_NAME)

    async def embed_batch(self, texts: tuple[str, ...]) -> tuple[tuple[float, ...], ...]:
        if not texts:
            return ()
        embeddings = await asyncio.to_thread(
            self._model.encode, list(texts), normalize_embeddings=True
        )
        return tuple(tuple(float(x) for x in vector) for vector in embeddings)
