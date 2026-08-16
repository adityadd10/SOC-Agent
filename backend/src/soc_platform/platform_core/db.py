"""Async SQLAlchemy engine, session factory, and shared declarative Base.

Every module's ORM models (added starting with whichever module first needs
persistence — e.g. `incidents/infrastructure/models.py`) import `Base` from here
and extend it, so `alembic/env.py` sees one unified `Base.metadata` for
autogenerate regardless of which bounded context a table belongs to
(docs/architecture/04-postgres-schema.md).
"""

from __future__ import annotations

from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from soc_platform.platform_core.config import get_settings


class Base(DeclarativeBase):
    """Shared declarative base for every module's ORM models."""


def make_engine() -> AsyncEngine:
    settings = get_settings()
    return create_async_engine(
        settings.database_url,
        pool_size=settings.database_pool_size,
        echo=settings.database_echo,
    )


engine: AsyncEngine = make_engine()
async_session_factory = async_sessionmaker(engine, expire_on_commit=False)


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency — one session per request, always closed on exit
    (including on exception, via the `async with` context manager)."""
    async with async_session_factory() as session:
        yield session
