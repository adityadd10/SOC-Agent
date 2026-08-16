"""SQLAlchemy ORM models for `playbooks` and `policies`, exactly as
specified in docs/architecture/04-postgres-schema.md §3: structural metadata
plus the full document `content` — Postgres is the source of truth for that
content; Qdrant stores chunked embeddings of it, not a duplicate copy of
meaning. Imported by `alembic/env.py` so `Base.metadata` sees them.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from soc_platform.platform_core.db import Base

_TZ = DateTime(timezone=True)


class _KnowledgeDocumentModel(Base):
    """Shared columns for `playbooks`/`policies` — same shape per M4 §3,
    kept as two tables (not one with a `kind` discriminator) because the
    doc explicitly models them as distinct entities with distinct
    Postgres-side lifecycles, even though Qdrant treats both uniformly via
    `doc_type` (docs/architecture/06-qdrant-design.md §3).
    """

    __abstract__ = True

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    title: Mapped[str] = mapped_column(String, nullable=False)
    category: Mapped[str] = mapped_column(String, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    mitre_techniques: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    content: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(_TZ, server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        _TZ, server_default=func.now(), onupdate=func.now(), nullable=False
    )


class PlaybookModel(_KnowledgeDocumentModel):
    __tablename__ = "playbooks"


class PolicyModel(_KnowledgeDocumentModel):
    __tablename__ = "policies"
