"""Domain types for Layer 5's write/ingestion path (Module M21). Retrieval
types (`RetrievedDocument` and friends) are Module M23's job, once the
Memory Manager actually exposes `retrieve()` to agents
(docs/architecture/06-qdrant-design.md §6) — this module only needs to get
content *into* Qdrant correctly.

Framework-free per docs/architecture/02-folder-structure.md §3.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from enum import StrEnum

from soc_platform.shared_kernel.domain.value_objects import DomainValueError


class DocType(StrEnum):
    """`knowledge_docs.doc_type` values
    (docs/architecture/06-qdrant-design.md §3) — the payload field that
    replaces having 4 separate Qdrant collections.
    """

    PLAYBOOK = "playbook"
    POLICY = "policy"
    MITRE_TECHNIQUE = "mitre_technique"
    ANALYST_NOTE = "analyst_note"


@dataclass(frozen=True, slots=True)
class SourceDocument:
    """One full document, before chunking — a playbook/policy row (M4's
    `playbooks`/`policies` tables), a `mitre_techniques` reference entry
    (M19), or (v2) an analyst note. What `document_loaders.py`
    (infrastructure) produces and `IngestKnowledgeDocsUseCase` consumes.
    """

    doc_id: str
    doc_type: DocType
    title: str
    content: str
    mitre_techniques: tuple[str, ...] = ()
    is_active: bool = True
    version: int = 1

    def __post_init__(self) -> None:
        if not self.doc_id.strip():
            raise DomainValueError("SourceDocument requires a non-empty doc_id")
        if not self.content.strip():
            raise DomainValueError("SourceDocument requires non-empty content")


@dataclass(frozen=True, slots=True)
class DocumentChunk:
    """Matches docs/architecture/06-qdrant-design.md §3's `knowledge_docs`
    payload schema exactly (minus the vector itself, which
    `EmbeddingService` produces separately — this type doesn't need to know
    embeddings exist).
    """

    doc_id: str
    doc_type: DocType
    title: str
    chunk_index: int
    chunk_text: str
    source_ref: str
    mitre_techniques: tuple[str, ...] = field(default_factory=tuple)
    is_active: bool = True
    version: int = 1

    def point_id(self) -> str:
        """A stable id for this chunk's Qdrant point — deterministic from
        `(doc_id, chunk_index)`, not random, so re-ingesting the same
        document upserts in place instead of duplicating points (the same
        "safe to re-run" discipline as every other loader in this codebase,
        e.g. `context_engine/infrastructure/seed_loader.py`).
        """
        return str(uuid.uuid5(uuid.NAMESPACE_URL, f"{self.doc_id}:{self.chunk_index}"))

    def payload(self) -> dict:
        return {
            "doc_id": self.doc_id,
            "doc_type": self.doc_type.value,
            "title": self.title,
            "chunk_index": self.chunk_index,
            "chunk_text": self.chunk_text,
            "source_ref": self.source_ref,
            "mitre_techniques": list(self.mitre_techniques),
            "is_active": self.is_active,
            "version": self.version,
        }
