"""Requires the live M8 infra stack (Postgres) — belongs in
tests/integration/, not beside context_engine's pure unit tests, per
docs/architecture/02-folder-structure.md §5.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from soc_platform.context_engine.infrastructure.historical_repository import (
    SqlAlchemyHistoricalContextRepository,
)
from soc_platform.events.domain.normalized_event import (
    Actor,
    EventStatus,
    NormalizedEvent,
    Severity,
)
from soc_platform.events.domain.raw_event import RawEvent
from soc_platform.events.domain.source_type import SourceType
from soc_platform.events.infrastructure.repository import (
    SqlAlchemyNormalizedEventRepository,
    SqlAlchemyRawEventRepository,
)
from soc_platform.platform_core.db import async_session_factory


async def _persist(session, *, user_id: str, category: str, class_name: str, time) -> None:
    raw = RawEvent(source_type=SourceType.AWS_CLOUDTRAIL, raw_payload={"seq": 1})
    await SqlAlchemyRawEventRepository(session).save(raw)

    normalized = NormalizedEvent(
        raw_event_id=raw.event_id,
        category=category,
        category_uid=3,
        class_name=class_name,
        class_uid=3002,
        activity_name="console_login",
        time=time,
        ingested_at=time,
        severity=Severity.INFORMATIONAL,
        status=EventStatus.SUCCESS,
        message="test",
        actor=Actor(user_id=user_id),
        dedup_key=f"test-{uuid.uuid4()}",
    )
    await SqlAlchemyNormalizedEventRepository(session).save(normalized)


@pytest.mark.asyncio
async def test_counts_only_matching_recent_events_for_the_same_actor() -> None:
    user_id = f"test-user-{uuid.uuid4()}"
    now = datetime.now(UTC)

    async with async_session_factory() as session:
        # Two matching events within the window...
        await _persist(
            session,
            user_id=user_id,
            category="IAM",
            class_name="Authentication",
            time=now - timedelta(hours=1),
        )
        await _persist(
            session,
            user_id=user_id,
            category="IAM",
            class_name="Authentication",
            time=now - timedelta(hours=2),
        )
        # ...one outside the 24h window...
        await _persist(
            session,
            user_id=user_id,
            category="IAM",
            class_name="Authentication",
            time=now - timedelta(hours=30),
        )
        # ...and one for a different actor entirely.
        await _persist(
            session,
            user_id=f"test-user-{uuid.uuid4()}",
            category="IAM",
            class_name="Authentication",
            time=now - timedelta(hours=1),
        )

    subject = NormalizedEvent(
        raw_event_id=uuid.uuid4(),
        category="IAM",
        category_uid=3,
        class_name="Authentication",
        class_uid=3002,
        activity_name="console_login",
        time=now,
        ingested_at=now,
        severity=Severity.INFORMATIONAL,
        status=EventStatus.SUCCESS,
        message="subject",
        actor=Actor(user_id=user_id),
    )

    async with async_session_factory() as session:
        repo = SqlAlchemyHistoricalContextRepository(session)
        result = await repo.build(subject)

    assert result.similar_event_count_24h == 2
    assert result.related_incident_ids == ()
    assert result.related_alert_ids == ()


@pytest.mark.asyncio
async def test_event_with_no_actor_or_device_returns_zero_without_querying() -> None:
    subject = NormalizedEvent(
        raw_event_id=uuid.uuid4(),
        category="IAM",
        category_uid=3,
        class_name="Authentication",
        class_uid=3002,
        activity_name="console_login",
        time=datetime.now(UTC),
        ingested_at=datetime.now(UTC),
        severity=Severity.INFORMATIONAL,
        status=EventStatus.SUCCESS,
        message="subject",
    )

    async with async_session_factory() as session:
        repo = SqlAlchemyHistoricalContextRepository(session)
        result = await repo.build(subject)

    assert result.similar_event_count_24h == 0
