"""`IngestKnowledgeDocsUseCase` (Module M21) — the Knowledge Layer's Qdrant
write path: chunk + embed + upsert into `knowledge_docs`. `SyncGraphUseCase`
(Module M22) is the Neo4j write path: upsert nodes/edges. `MemoryManagerService`
(Module M23) is the retrieval gateway agents will actually depend on
(docs/architecture/01-system-architecture.md §5) — it wraps `VectorStore`/
`GraphStore` read access behind one class, the sole one permitted to hold a
live Qdrant/Neo4j client at runtime; it doesn't replace the write use cases
above, which stay separate composition roots (`interfaces/workers/
{ingest_knowledge_main,sync_graph_main}.py`).
"""

from soc_platform.knowledge.application.ingest import IngestKnowledgeDocsUseCase, IngestResult
from soc_platform.knowledge.application.memory_manager import MemoryManagerService
from soc_platform.knowledge.application.sync_graph import SyncGraphUseCase, SyncResult

__all__ = [
    "IngestKnowledgeDocsUseCase",
    "IngestResult",
    "MemoryManagerService",
    "SyncGraphUseCase",
    "SyncResult",
]
