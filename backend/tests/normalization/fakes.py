"""Test doubles implementing the ports `NormalizationPipeline` depends on
(`events/domain/ports.py`, `normalization/domain/ports.py`) — what makes the
pipeline testable without a live Kafka broker or Postgres, mirroring
tests/generator/fakes.py's role for `GenerationRunner`.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from soc_platform.events.domain.normalized_event import EventStatus, NormalizedEvent, Severity
from soc_platform.events.domain.raw_event import RawEvent
from soc_platform.normalization.domain.dedup import compute_dedup_key


class FakeRawEventRepository:
    def __init__(self) -> None:
        self.saved: list[RawEvent] = []

    async def save(self, raw_event: RawEvent) -> None:
        self.saved.append(raw_event)


class FakeNormalizedEventRepository:
    """`existing_dedup_keys` lets a test pre-seed a collision, exactly like a
    row already sitting in Postgres from a prior delivery of the same event.
    """

    def __init__(self, existing_dedup_keys: set[str] | None = None) -> None:
        self.saved: list[NormalizedEvent] = []
        self._dedup_keys = set(existing_dedup_keys or set())

    async def save(self, normalized_event: NormalizedEvent) -> bool:
        if normalized_event.dedup_key in self._dedup_keys:
            return False
        self._dedup_keys.add(normalized_event.dedup_key)
        self.saved.append(normalized_event)
        return True


class FakeNormalizedEventPublisher:
    def __init__(self) -> None:
        self.published: list[NormalizedEvent] = []

    async def publish(self, normalized_event: NormalizedEvent) -> None:
        self.published.append(normalized_event)


class FakeDlqPublisher:
    def __init__(self) -> None:
        self.published: list[tuple[RawEvent, str]] = []

    async def publish(self, raw_event: RawEvent, reason: str) -> None:
        self.published.append((raw_event, reason))


def make_normalized_event(
    raw_event: RawEvent,
    *,
    time: datetime | None = None,
    dedup_key: str | None = None,
) -> NormalizedEvent:
    """A minimal, valid NormalizedEvent for a fake mapper to return —
    deliberately simple, since these tests are about pipeline orchestration
    (dedup/validation/DLQ routing), not mapping logic (covered by
    tests/normalization/test_mappers.py).
    """
    event_time = time or datetime.now(UTC)
    key = dedup_key or compute_dedup_key(
        raw_event.source_type, "test-entity", "test_activity", event_time
    )
    return NormalizedEvent(
        raw_event_id=raw_event.event_id,
        category="Test Category",
        category_uid=1,
        class_name="Test Class",
        class_uid=1001,
        activity_name="test_activity",
        time=event_time,
        ingested_at=raw_event.ingestion_ts,
        severity=Severity.INFORMATIONAL,
        status=EventStatus.SUCCESS,
        message="test event",
        ground_truth=raw_event.ground_truth,
        dedup_key=key,
    )


class FakeMapper:
    """Returns a fixed NormalizedEvent (or raises, if `should_raise` is set)
    — a stand-in for a real M16 mapper, since the pipeline only needs to know
    a mapper exists and either succeeds or fails.
    """

    def __init__(
        self,
        *,
        should_raise: bool = False,
        future_by: timedelta | None = None,
        dedup_key: str | None = None,
    ) -> None:
        self._should_raise = should_raise
        self._future_by = future_by
        self._dedup_key = dedup_key

    def map(self, raw_event: RawEvent) -> NormalizedEvent:
        if self._should_raise:
            raise ValueError("simulated malformed payload")
        time = datetime.now(UTC) + self._future_by if self._future_by else None
        return make_normalized_event(raw_event, time=time, dedup_key=self._dedup_key)
