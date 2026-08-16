"""SQLAlchemy ORM models for `raw_events` and `normalized_events`, exactly as
specified in docs/architecture/04-postgres-schema.md §3 — the first tables
this codebase persists (Module M17). Imported by `alembic/env.py` so
`Base.metadata` (and therefore `alembic revision --autogenerate`) sees them.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from soc_platform.platform_core.db import Base

# M4 §3 specifies `timestamptz` for every timestamp column — SQLAlchemy's
# bare `Mapped[datetime]` maps to a timezone-*naive* TIMESTAMP by default, so
# every timestamp column below is explicit about `DateTime(timezone=True)`
# rather than relying on the type-map default.
_TZ = DateTime(timezone=True)


class RawEventModel(Base):
    __tablename__ = "raw_events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    source_type: Mapped[str] = mapped_column(nullable=False)
    ingestion_ts: Mapped[datetime] = mapped_column(_TZ, nullable=False)
    raw_payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    # Nullable + isolated column per M4 §4's access rule: only
    # generator/infrastructure and the M36 evaluation harness may SELECT it.
    synthetic_ground_truth: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(_TZ, server_default=func.now(), nullable=False)


class NormalizedEventModel(Base):
    __tablename__ = "normalized_events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    raw_event_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("raw_events.id"), nullable=False
    )
    # Unique — this column IS the dedup enforcement mechanism (M4 §3): a
    # second insert with the same dedup_key raises IntegrityError, which the
    # repository (infrastructure/repository.py) turns into a `False` return
    # rather than letting it propagate as an error.
    dedup_key: Mapped[str] = mapped_column(unique=True, nullable=False)
    category: Mapped[str] = mapped_column(nullable=False)
    category_uid: Mapped[int] = mapped_column(nullable=False)
    class_name: Mapped[str] = mapped_column(nullable=False)
    class_uid: Mapped[int] = mapped_column(nullable=False)
    activity_name: Mapped[str] = mapped_column(nullable=False)
    time: Mapped[datetime] = mapped_column(_TZ, nullable=False)
    ingested_at: Mapped[datetime] = mapped_column(_TZ, nullable=False)
    severity: Mapped[str] = mapped_column(nullable=False)
    status: Mapped[str] = mapped_column(nullable=False)
    actor: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    device: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    src_endpoint: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    dst_endpoint: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    message: Mapped[str] = mapped_column(nullable=False)
    observables: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    unmapped: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    synthetic_ground_truth: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(_TZ, server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_normalized_events_time", "time"),
        Index("ix_normalized_events_category_class", "category", "class_name"),
        Index("ix_normalized_events_observables_gin", "observables", postgresql_using="gin"),
    )
