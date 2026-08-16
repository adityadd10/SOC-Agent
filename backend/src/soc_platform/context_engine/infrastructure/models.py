"""SQLAlchemy ORM models for `assets`, `users` (Module M18), and
`mitre_techniques` (Module M19) — exactly as specified in
docs/architecture/04-postgres-schema.md §3. Imported by `alembic/env.py` so
`Base.metadata` (and therefore `alembic revision --autogenerate`) sees them.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from soc_platform.platform_core.db import Base

# M4 §3 specifies `timestamptz` for every timestamp column — see
# events/infrastructure/models.py's identical note on why this is explicit
# rather than left to SQLAlchemy's timezone-naive default.
_TZ = DateTime(timezone=True)


class AssetModel(Base):
    __tablename__ = "assets"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(nullable=False)
    criticality: Mapped[str] = mapped_column(nullable=False)
    owner: Mapped[str] = mapped_column(nullable=False)
    environment: Mapped[str] = mapped_column(nullable=False)
    tags: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(_TZ, server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        _TZ, server_default=func.now(), onupdate=func.now(), nullable=False
    )


class MitreTechniqueModel(Base):
    __tablename__ = "mitre_techniques"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(nullable=False)
    tactics: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    description: Mapped[str] = mapped_column(nullable=False)


class UserModel(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    username: Mapped[str] = mapped_column(nullable=False, unique=True)
    department: Mapped[str] = mapped_column(nullable=False)
    is_privileged: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    normal_locations: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    normal_login_hours: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    manager_id: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(_TZ, server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        _TZ, server_default=func.now(), onupdate=func.now(), nullable=False
    )
