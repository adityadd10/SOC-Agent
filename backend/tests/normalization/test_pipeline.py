"""Unit tests for NormalizationPipeline — pure orchestration, exercised with
fakes (tests/normalization/fakes.py), no live Kafka/Postgres required. The
four outcomes this proves map directly onto
docs/architecture/03-event-schemas.md §6's validation rules.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from soc_platform.events.domain.behavior_class import BehaviorClass
from soc_platform.events.domain.ground_truth import GroundTruth
from soc_platform.events.domain.raw_event import RawEvent
from soc_platform.events.domain.source_type import SourceType
from soc_platform.normalization.application.pipeline import (
    NormalizationPipeline,
    PipelineOutcome,
)
from soc_platform.normalization.application.registry import (
    MapperRegistry,
    UnregisteredMapperError,
)
from tests.normalization.fakes import (
    FakeDlqPublisher,
    FakeMapper,
    FakeNormalizedEventPublisher,
    FakeNormalizedEventRepository,
    FakeRawEventRepository,
)


def _raw_event() -> RawEvent:
    return RawEvent(
        source_type=SourceType.DNS,
        raw_payload={"query": "example.com"},
        ground_truth=GroundTruth(is_malicious=False, behavior_class=BehaviorClass.NORMAL),
    )


def _build_pipeline(
    mapper,
    *,
    raw_repo=None,
    normalized_repo=None,
    normalized_publisher=None,
    dlq_publisher=None,
):
    registry = MapperRegistry()
    registry.register(SourceType.DNS, mapper)
    return NormalizationPipeline(
        mapper_registry=registry,
        raw_event_repository=raw_repo or FakeRawEventRepository(),
        normalized_event_repository=normalized_repo or FakeNormalizedEventRepository(),
        normalized_event_publisher=normalized_publisher or FakeNormalizedEventPublisher(),
        dlq_publisher=dlq_publisher or FakeDlqPublisher(),
    )


class TestNormalizationPipeline:
    async def test_every_raw_event_is_persisted_regardless_of_outcome(self) -> None:
        raw_repo = FakeRawEventRepository()
        pipeline = _build_pipeline(FakeMapper(should_raise=True), raw_repo=raw_repo)
        raw_event = _raw_event()

        await pipeline.process(raw_event)

        assert raw_repo.saved == [raw_event]

    async def test_successful_mapping_persists_and_publishes(self) -> None:
        normalized_repo = FakeNormalizedEventRepository()
        publisher = FakeNormalizedEventPublisher()
        pipeline = _build_pipeline(
            FakeMapper(), normalized_repo=normalized_repo, normalized_publisher=publisher
        )

        result = await pipeline.process(_raw_event())

        assert result.outcome == PipelineOutcome.NORMALIZED
        assert len(normalized_repo.saved) == 1
        assert len(publisher.published) == 1
        assert normalized_repo.saved[0] is publisher.published[0]

    async def test_mapper_exception_routes_to_dlq_and_does_not_publish(self) -> None:
        dlq = FakeDlqPublisher()
        publisher = FakeNormalizedEventPublisher()
        pipeline = _build_pipeline(
            FakeMapper(should_raise=True), dlq_publisher=dlq, normalized_publisher=publisher
        )
        raw_event = _raw_event()

        result = await pipeline.process(raw_event)

        assert result.outcome == PipelineOutcome.DLQ
        assert dlq.published == [(raw_event, dlq.published[0][1])]
        assert "simulated malformed payload" in dlq.published[0][1]
        assert publisher.published == []

    async def test_future_timestamp_beyond_skew_tolerance_routes_to_dlq(self) -> None:
        dlq = FakeDlqPublisher()
        normalized_repo = FakeNormalizedEventRepository()
        pipeline = _build_pipeline(
            FakeMapper(future_by=timedelta(hours=1)),
            dlq_publisher=dlq,
            normalized_repo=normalized_repo,
        )

        result = await pipeline.process(_raw_event())

        assert result.outcome == PipelineOutcome.DLQ
        assert len(dlq.published) == 1
        assert normalized_repo.saved == []

    async def test_dedup_collision_is_dropped_but_not_treated_as_an_error(self) -> None:
        dedup_key = "deterministic-key-for-this-test"
        normalized_repo = FakeNormalizedEventRepository(existing_dedup_keys={dedup_key})
        publisher = FakeNormalizedEventPublisher()
        pipeline = _build_pipeline(
            FakeMapper(dedup_key=dedup_key),
            normalized_repo=normalized_repo,
            normalized_publisher=publisher,
        )

        result = await pipeline.process(_raw_event())

        assert result.outcome == PipelineOutcome.DEDUPED
        assert normalized_repo.saved == []  # the pre-seeded collision, not a new row
        assert publisher.published == []  # a dropped duplicate must never reach downstream

    async def test_unregistered_source_raises_rather_than_being_swallowed(self) -> None:
        registry = MapperRegistry()  # nothing registered
        pipeline = NormalizationPipeline(
            mapper_registry=registry,
            raw_event_repository=FakeRawEventRepository(),
            normalized_event_repository=FakeNormalizedEventRepository(),
            normalized_event_publisher=FakeNormalizedEventPublisher(),
            dlq_publisher=FakeDlqPublisher(),
        )

        with pytest.raises(UnregisteredMapperError):
            await pipeline.process(_raw_event())
