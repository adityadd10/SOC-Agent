"""Requires the live M8 infra stack (Neo4j) — belongs in
tests/integration/, not beside knowledge's pure unit tests, per
docs/architecture/02-folder-structure.md §5.

Runs the real `Neo4jGraphStore` against the real Neo4j service, then reads
nodes/edges back with an independent Cypher query — proving the actual
Cypher (not just that the pure use case, tests/knowledge/test_sync_graph.py,
orchestrates a fake correctly).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest

from soc_platform.knowledge.domain.graph_models import AssetNode, HasAccessToEdge, UserNode
from soc_platform.knowledge.infrastructure.neo4j_adapter import Neo4jGraphStore
from soc_platform.platform_core.config import get_settings


@pytest.mark.asyncio
async def test_asset_upsert_is_idempotent_and_updates_attributes() -> None:
    settings = get_settings()
    asset_id = f"test-asset-{uuid.uuid4()}"
    store = Neo4jGraphStore(settings.neo4j_uri, settings.neo4j_user, settings.neo4j_password)
    try:
        await store.ensure_constraints()
        await store.upsert_assets(
            (AssetNode(asset_id=asset_id, criticality="tier3", environment="development"),)
        )
        # Re-upsert with different attributes — MERGE should update in
        # place, not create a second node.
        await store.upsert_assets(
            (AssetNode(asset_id=asset_id, criticality="tier0", environment="production"),)
        )

        async with store._driver.session() as session:  # noqa: SLF001 — test-only introspection
            result = await session.run(
                "MATCH (a:Asset {asset_id: $id}) RETURN a.criticality AS c, a.environment AS e",
                id=asset_id,
            )
            records = [record async for record in result]
    finally:
        await store.close()

    assert len(records) == 1
    assert records[0]["c"] == "tier0"
    assert records[0]["e"] == "production"


@pytest.mark.asyncio
async def test_has_access_to_edge_connects_real_user_and_asset_nodes() -> None:
    settings = get_settings()
    marker = str(uuid.uuid4())
    user_id = f"test-user-{marker}"
    asset_id = f"test-asset-{marker}"
    since = datetime.now(UTC)

    store = Neo4jGraphStore(settings.neo4j_uri, settings.neo4j_user, settings.neo4j_password)
    try:
        await store.upsert_users((UserNode(user_id=user_id, is_privileged=True, department="IT"),))
        await store.upsert_assets(
            (AssetNode(asset_id=asset_id, criticality="tier1", environment="production"),)
        )
        edge = HasAccessToEdge(user_id=user_id, asset_id=asset_id, since=since)
        await store.upsert_has_access_to((edge,))

        async with store._driver.session() as session:  # noqa: SLF001
            result = await session.run(
                """
                MATCH (u:User {user_id: $user_id})
                      -[r:HAS_ACCESS_TO]->(a:Asset {asset_id: $asset_id})
                RETURN r.since AS since
                """,
                user_id=user_id,
                asset_id=asset_id,
            )
            records = [record async for record in result]
    finally:
        await store.close()

    assert len(records) == 1


@pytest.mark.asyncio
async def test_missing_edge_endpoint_is_skipped_not_erroring() -> None:
    """MATCH (not MERGE) on the edge's endpoints — a user/asset that
    doesn't exist in the graph yet must not silently spring into being as a
    bare, attribute-less node.
    """
    settings = get_settings()
    marker = str(uuid.uuid4())
    store = Neo4jGraphStore(settings.neo4j_uri, settings.neo4j_user, settings.neo4j_password)
    try:
        await store.upsert_has_access_to(
            (
                HasAccessToEdge(
                    user_id=f"nonexistent-user-{marker}",
                    asset_id=f"nonexistent-asset-{marker}",
                    since=datetime.now(UTC),
                ),
            )
        )

        async with store._driver.session() as session:  # noqa: SLF001
            result = await session.run(
                "MATCH (u:User {user_id: $id}) RETURN u", id=f"nonexistent-user-{marker}"
            )
            records = [record async for record in result]
    finally:
        await store.close()

    assert records == []
