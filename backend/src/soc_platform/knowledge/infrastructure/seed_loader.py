"""Loads the versioned seed fixtures (`data/seed/{playbooks,policies}.json`
— see `interfaces/workers/generate_seed_data_main.py`) into Postgres.
`INSERT ... ON CONFLICT DO UPDATE` keyed on the primary key, mirroring
`context_engine/infrastructure/seed_loader.py`'s discipline.
"""

from __future__ import annotations

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import DeclarativeBase

from soc_platform.knowledge.infrastructure.models import PlaybookModel, PolicyModel


async def _upsert(session: AsyncSession, model: type[DeclarativeBase], records: list[dict]) -> None:
    for record in records:
        stmt = pg_insert(model).values(**record)
        stmt = stmt.on_conflict_do_update(
            index_elements=["id"],
            set_={col: stmt.excluded[col] for col in record if col != "id"},
        )
        await session.execute(stmt)
    await session.commit()


async def upsert_playbooks(session: AsyncSession, records: list[dict]) -> None:
    await _upsert(session, PlaybookModel, records)


async def upsert_policies(session: AsyncSession, records: list[dict]) -> None:
    await _upsert(session, PolicyModel, records)
