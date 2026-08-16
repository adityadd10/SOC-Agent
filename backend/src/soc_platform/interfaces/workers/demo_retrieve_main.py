"""CLI entrypoint demonstrating Module M23's `MemoryManagerService` end to
end: a handful of real semantic queries against `knowledge_docs` (M21's
ingested content) and a real `blast_radius` call against a real seeded asset
(M22's populated graph) — the composition root for a use case with no HTTP
endpoint yet (Module M24's agents are `MemoryManagerService`'s real future
caller), the same pattern as `demo_build_context_main.py` (M20).

    python -m soc_platform.interfaces.workers.demo_retrieve_main
"""

from __future__ import annotations

import asyncio
import logging

from soc_platform.knowledge.application.memory_manager import MemoryManagerService
from soc_platform.knowledge.domain.retrieval_models import CollectionName
from soc_platform.knowledge.infrastructure.bge_embedding_service import BgeEmbeddingService
from soc_platform.knowledge.infrastructure.neo4j_adapter import Neo4jGraphStore
from soc_platform.knowledge.infrastructure.qdrant_adapter import QdrantVectorStore
from soc_platform.platform_core.config import get_settings
from soc_platform.platform_core.logging import configure_logging

logger = logging.getLogger(__name__)

_DEMO_QUERIES = (
    "someone is guessing passwords repeatedly against one account",
    "a user logged in from a country they have never visited before",
    "an attacker disabled the audit logs to hide their tracks",
    "suspicious powershell command connecting to a remote server",
)

# A real M18 seed asset — see context_engine/README.md.
_DEMO_ASSET_ID = "prod-db-01.corp.local"


async def main() -> None:
    configure_logging()
    settings = get_settings()

    vector_store = QdrantVectorStore(settings.qdrant_url)
    graph_store = Neo4jGraphStore(settings.neo4j_uri, settings.neo4j_user, settings.neo4j_password)
    try:
        memory = MemoryManagerService(
            embedding_service=BgeEmbeddingService(),
            vector_store=vector_store,
            graph_store=graph_store,
        )

        for query in _DEMO_QUERIES:
            hits = await memory.retrieve(query, CollectionName.KNOWLEDGE_DOCS.value, top_k=1)
            top = hits[0] if hits else None
            logger.info(
                "%r -> %s (score=%.3f)",
                query,
                top.payload.get("title") if top else "no results",
                top.score if top else 0.0,
            )

        blast = await memory.blast_radius(_DEMO_ASSET_ID)
        logger.info(
            "blast_radius(%s): %d related nodes (0 expected until Module M24 "
            "populates Incident/INVOLVES_ASSET — see knowledge/README.md)",
            _DEMO_ASSET_ID,
            len(blast),
        )
    finally:
        await vector_store.close()
        await graph_store.close()


if __name__ == "__main__":
    asyncio.run(main())
