"""Requires the live M8 infra stack (Postgres) — belongs in
tests/integration/, not beside context_engine's pure unit tests, per
docs/architecture/02-folder-structure.md §5.

Exercises the real path: `seed_loader`'s upsert against the actual
`assets`/`users` tables (M18's Alembic migration), then
`SqlAlchemyAssetRepository`/`SqlAlchemyUserRepository` reading it back.
"""

from __future__ import annotations

import uuid

import pytest

from soc_platform.context_engine.domain.models import AssetCriticality, Environment
from soc_platform.context_engine.infrastructure.repository import (
    SqlAlchemyAssetRepository,
    SqlAlchemyUserRepository,
)
from soc_platform.context_engine.infrastructure.seed_loader import upsert_assets, upsert_users
from soc_platform.platform_core.db import async_session_factory


@pytest.mark.asyncio
async def test_asset_round_trips_through_upsert_and_repository() -> None:
    # Unique id per test run — assets/users are long-lived reference data,
    # not event-shaped, so there's no dedup mechanism to lean on here; a
    # fresh id per run is what keeps repeated runs independent instead.
    asset_id = f"test-asset-{uuid.uuid4()}"

    async with async_session_factory() as session:
        await upsert_assets(
            session,
            [
                {
                    "id": asset_id,
                    "name": "Test Asset",
                    "criticality": "tier1",
                    "owner": "platform-engineering",
                    "environment": "production",
                    "tags": ["asset_type:test"],
                }
            ],
        )

    async with async_session_factory() as session:
        repo = SqlAlchemyAssetRepository(session)
        found = await repo.get(asset_id)
        missing = await repo.get(f"does-not-exist-{uuid.uuid4()}")

    assert found is not None
    assert found.name == "Test Asset"
    assert found.criticality == AssetCriticality.TIER1
    assert found.environment == Environment.PRODUCTION
    assert found.tags == ("asset_type:test",)
    assert missing is None


@pytest.mark.asyncio
async def test_reloading_the_same_asset_id_updates_rather_than_duplicates() -> None:
    asset_id = f"test-asset-{uuid.uuid4()}"
    base = {
        "id": asset_id,
        "name": "Before",
        "criticality": "tier3",
        "owner": "platform-engineering",
        "environment": "development",
        "tags": [],
    }

    async with async_session_factory() as session:
        await upsert_assets(session, [base])

    async with async_session_factory() as session:
        await upsert_assets(session, [{**base, "name": "After", "criticality": "tier0"}])

    async with async_session_factory() as session:
        repo = SqlAlchemyAssetRepository(session)
        found = await repo.get(asset_id)

    assert found is not None
    assert found.name == "After"
    assert found.criticality == AssetCriticality.TIER0


@pytest.mark.asyncio
async def test_user_round_trips_by_id_and_by_username() -> None:
    marker = str(uuid.uuid4())
    user_id = f"test-user-{marker}"
    username = f"t.user.{marker}"

    async with async_session_factory() as session:
        await upsert_users(
            session,
            [
                {
                    "id": user_id,
                    "username": username,
                    "department": "Security",
                    "is_privileged": True,
                    "normal_locations": ["us-east-1"],
                    "normal_login_hours": {
                        "start_hour_utc": 8,
                        "end_hour_utc": 18,
                        "timezone": "UTC",
                    },
                    "manager_id": None,
                }
            ],
        )

    async with async_session_factory() as session:
        repo = SqlAlchemyUserRepository(session)
        by_id = await repo.get(user_id)
        by_username = await repo.get_by_username(username)
        missing = await repo.get_by_username(f"nobody-{marker}")

    assert by_id is not None
    assert by_id.is_privileged is True
    assert by_id.normal_login_hours is not None
    assert by_id.normal_login_hours.start_hour_utc == 8
    assert by_username is not None
    assert by_username.user_id == user_id
    assert missing is None
