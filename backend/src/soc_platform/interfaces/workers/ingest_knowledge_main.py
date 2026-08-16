"""CLI entrypoint for Module M21's knowledge ingestion: loads real
playbook/policy/MITRE-technique content from Postgres
(`knowledge/infrastructure/document_loaders.py`), chunks + embeds it (BGE,
self-hosted), and upserts it into Qdrant's `knowledge_docs` collection.

Reuses the backend-api Docker image with CMD overridden, same pattern as
every other worker in this file's package:

    python -m soc_platform.interfaces.workers.ingest_knowledge_main
"""

from __future__ import annotations

import asyncio
import logging

from soc_platform.knowledge.application.ingest import IngestKnowledgeDocsUseCase
from soc_platform.knowledge.infrastructure.bge_embedding_service import BgeEmbeddingService
from soc_platform.knowledge.infrastructure.document_loaders import load_all_source_documents
from soc_platform.knowledge.infrastructure.qdrant_adapter import QdrantVectorStore
from soc_platform.platform_core.config import get_settings
from soc_platform.platform_core.db import async_session_factory
from soc_platform.platform_core.logging import configure_logging

logger = logging.getLogger(__name__)


async def main() -> None:
    configure_logging()
    settings = get_settings()

    async with async_session_factory() as session:
        documents = await load_all_source_documents(session)

    logger.info("Loaded %d source documents from Postgres", len(documents))

    vector_store = QdrantVectorStore(settings.qdrant_url)
    try:
        use_case = IngestKnowledgeDocsUseCase(
            embedding_service=BgeEmbeddingService(), vector_store=vector_store
        )
        result = await use_case.ingest(documents)
    finally:
        await vector_store.close()

    logger.info(
        "Ingested %d documents (%d chunks) into knowledge_docs",
        result.documents,
        result.chunks,
    )


if __name__ == "__main__":
    asyncio.run(main())
