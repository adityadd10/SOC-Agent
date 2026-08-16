"""SQLAlchemy-backed implementations of the ports in `domain/ports.py`."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from soc_platform.context_engine.domain.models import (
    ActorContext,
    AssetContext,
    AssetCriticality,
    Environment,
    MitreTechniqueReference,
    NormalLoginHours,
)
from soc_platform.context_engine.infrastructure.models import (
    AssetModel,
    MitreTechniqueModel,
    UserModel,
)


class SqlAlchemyAssetRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, asset_id: str) -> AssetContext | None:
        row = await self._session.get(AssetModel, asset_id)
        if row is None:
            return None
        return _asset_from_row(row)


class SqlAlchemyUserRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, user_id: str) -> ActorContext | None:
        row = await self._session.get(UserModel, user_id)
        if row is None:
            return None
        return _actor_from_row(row)

    async def get_by_username(self, username: str) -> ActorContext | None:
        result = await self._session.execute(
            select(UserModel).where(UserModel.username == username)
        )
        row = result.scalar_one_or_none()
        if row is None:
            return None
        return _actor_from_row(row)


class SqlAlchemyMitreTechniqueRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, technique_id: str) -> MitreTechniqueReference | None:
        row = await self._session.get(MitreTechniqueModel, technique_id)
        if row is None:
            return None
        return _technique_from_row(row)

    async def list_all(self) -> tuple[MitreTechniqueReference, ...]:
        result = await self._session.execute(select(MitreTechniqueModel))
        return tuple(_technique_from_row(row) for row in result.scalars())


def _technique_from_row(row: MitreTechniqueModel) -> MitreTechniqueReference:
    return MitreTechniqueReference(
        technique_id=row.id,
        name=row.name,
        tactics=tuple(row.tactics),
        description=row.description,
    )


def _asset_from_row(row: AssetModel) -> AssetContext:
    return AssetContext(
        asset_id=row.id,
        name=row.name,
        criticality=AssetCriticality(row.criticality),
        owner=row.owner,
        environment=Environment(row.environment),
        tags=tuple(row.tags) if row.tags else (),
    )


def _actor_from_row(row: UserModel) -> ActorContext:
    hours = None
    if row.normal_login_hours:
        hours = NormalLoginHours(
            start_hour_utc=row.normal_login_hours["start_hour_utc"],
            end_hour_utc=row.normal_login_hours["end_hour_utc"],
            timezone=row.normal_login_hours.get("timezone", "UTC"),
        )
    return ActorContext(
        user_id=row.id,
        username=row.username,
        department=row.department,
        is_privileged=row.is_privileged,
        normal_locations=tuple(row.normal_locations),
        normal_login_hours=hours,
    )
