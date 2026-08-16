"""Loads real content from Postgres into the node/edge batches
`SyncGraphUseCase` needs. Node loaders reuse Modules M18/M19/M21's tables
directly. The two edge loaders (`load_has_access_to_edges`,
`load_seen_on_edges`) are genuinely derived, computed facts, not asserted
data — real `SQL` aggregation over `normalized_events` (M17), resolving
user/asset identity with the exact same priority
`context_engine/application/build_context.py::BuildContextUseCase` uses
(`actor.user_id` then `actor.username`; `device.hostname` then
`actor.account_id`) so the graph and the Context Engine agree on what "this
event's user/asset" means.
"""

from __future__ import annotations

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from soc_platform.context_engine.infrastructure.models import AssetModel, UserModel
from soc_platform.context_engine.infrastructure.repository import (
    SqlAlchemyMitreTechniqueRepository,
)
from soc_platform.knowledge.domain.graph_models import (
    AssetNode,
    HasAccessToEdge,
    PlaybookNode,
    SeenOnEdge,
    TechniqueNode,
    UserNode,
)
from soc_platform.knowledge.infrastructure.models import PlaybookModel

_HAS_ACCESS_TO_QUERY = text(
    """
    WITH resolved AS (
        SELECT
            COALESCE(u1.id, u2.id) AS user_id,
            COALESCE(a1.id, a2.id) AS asset_id,
            ne.time AS time
        FROM normalized_events ne
        LEFT JOIN users u1 ON u1.id = ne.actor ->> 'user_id'
        LEFT JOIN users u2 ON u2.username = ne.actor ->> 'username'
        LEFT JOIN assets a1 ON a1.id = ne.device ->> 'hostname'
        LEFT JOIN assets a2 ON a2.id = ne.actor ->> 'account_id'
    )
    SELECT user_id, asset_id, min(time) AS since
    FROM resolved
    WHERE user_id IS NOT NULL AND asset_id IS NOT NULL
    GROUP BY user_id, asset_id
    """
)

_SEEN_ON_QUERY = text(
    """
    WITH resolved AS (
        SELECT
            COALESCE(a1.id, a2.id) AS asset_id,
            obs.value ->> 'type' AS observable_type,
            obs.value ->> 'value' AS observable_value,
            ne.time AS time
        FROM normalized_events ne
        CROSS JOIN LATERAL jsonb_array_elements(ne.observables) AS obs(value)
        LEFT JOIN assets a1 ON a1.id = ne.device ->> 'hostname'
        LEFT JOIN assets a2 ON a2.id = ne.actor ->> 'account_id'
    )
    SELECT asset_id, observable_type, observable_value,
           min(time) AS first_seen, max(time) AS last_seen
    FROM resolved
    WHERE asset_id IS NOT NULL AND observable_type IN ('ip', 'domain')
    GROUP BY asset_id, observable_type, observable_value
    """
)


async def load_asset_nodes(session: AsyncSession) -> tuple[AssetNode, ...]:
    result = await session.execute(select(AssetModel))
    return tuple(
        AssetNode(asset_id=row.id, criticality=row.criticality, environment=row.environment)
        for row in result.scalars()
    )


async def load_user_nodes(session: AsyncSession) -> tuple[UserNode, ...]:
    result = await session.execute(select(UserModel))
    return tuple(
        UserNode(user_id=row.id, is_privileged=row.is_privileged, department=row.department)
        for row in result.scalars()
    )


async def load_technique_nodes(session: AsyncSession) -> tuple[TechniqueNode, ...]:
    techniques = await SqlAlchemyMitreTechniqueRepository(session).list_all()
    return tuple(
        TechniqueNode(technique_id=t.technique_id, name=t.name, tactics=t.tactics)
        for t in techniques
    )


async def load_playbook_nodes(session: AsyncSession) -> tuple[PlaybookNode, ...]:
    result = await session.execute(select(PlaybookModel).where(PlaybookModel.is_active))
    return tuple(PlaybookNode(playbook_id=str(row.id), title=row.title) for row in result.scalars())


async def load_has_access_to_edges(session: AsyncSession) -> tuple[HasAccessToEdge, ...]:
    result = await session.execute(_HAS_ACCESS_TO_QUERY)
    return tuple(
        HasAccessToEdge(user_id=row.user_id, asset_id=row.asset_id, since=row.since)
        for row in result
    )


async def load_seen_on_edges(session: AsyncSession) -> tuple[SeenOnEdge, ...]:
    result = await session.execute(_SEEN_ON_QUERY)
    return tuple(
        SeenOnEdge(
            observable_type=row.observable_type,
            observable_value=row.observable_value,
            asset_id=row.asset_id,
            first_seen=row.first_seen,
            last_seen=row.last_seen,
        )
        for row in result
    )
