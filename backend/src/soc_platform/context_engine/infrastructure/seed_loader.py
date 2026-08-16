"""Loads the versioned seed fixtures (`data/seed/{assets,users,
mitre_techniques}.json` — see `interfaces/workers/generate_seed_data_main.py`
for how they're produced) into Postgres. `INSERT ... ON CONFLICT DO UPDATE`
keyed on the primary key, not a plain insert — reloading the same fixture
file is meant to be safe to run repeatedly (redeploys, dev resets), matching
the upsert discipline already established in
`events/infrastructure/repository.py`.

Takes plain `dict` records (straight from `json.load`), not the domain
dataclasses (`AssetContext`/`ActorContext`/`MitreTechniqueReference`) — those
model what the Context Engine *reads back*, not the seed file's on-disk
shape, which is intentionally one step more primitive (e.g. `tags` as a bare
JSON list, not a typed tuple).
"""

from __future__ import annotations

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import DeclarativeBase

from soc_platform.context_engine.infrastructure.models import (
    AssetModel,
    MitreTechniqueModel,
    UserModel,
)


async def _upsert(session: AsyncSession, model: type[DeclarativeBase], records: list[dict]) -> None:
    for record in records:
        stmt = pg_insert(model).values(**record)
        stmt = stmt.on_conflict_do_update(
            index_elements=["id"],
            set_={col: stmt.excluded[col] for col in record if col != "id"},
        )
        await session.execute(stmt)
    await session.commit()


async def upsert_assets(session: AsyncSession, records: list[dict]) -> None:
    await _upsert(session, AssetModel, records)


async def upsert_users(session: AsyncSession, records: list[dict]) -> None:
    await _upsert(session, UserModel, records)


async def upsert_mitre_techniques(session: AsyncSession, records: list[dict]) -> None:
    await _upsert(session, MitreTechniqueModel, records)
