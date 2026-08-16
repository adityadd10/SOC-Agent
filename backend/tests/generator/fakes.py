"""Test doubles implementing the generator ports (domain/ports.py) — what makes
GenerationRunner testable without a live Kafka broker or a real per-source
generator (neither of which exist as of Module M12).
"""

from __future__ import annotations

from soc_platform.events.domain.behavior_class import BehaviorClass
from soc_platform.events.domain.ground_truth import GroundTruth
from soc_platform.events.domain.raw_event import RawEvent
from soc_platform.events.domain.source_type import SourceType


class FakeSourceGenerator:
    """Produces a trivially-shaped payload — stands in for a real M13/M14
    generator, which cares about mimicking an actual source's schema. This one
    only needs to prove the framework (envelope, ground truth, publishing)
    works, so its payload content is deliberately uninteresting.
    """

    def __init__(self, source_type: SourceType = SourceType.AWS_CLOUDTRAIL) -> None:
        self.source_type = source_type
        self.calls: list[BehaviorClass] = []

    def generate(self, behavior_class: BehaviorClass) -> RawEvent:
        self.calls.append(behavior_class)
        return RawEvent(
            source_type=self.source_type,
            raw_payload={"note": "fake event for framework testing", "seq": len(self.calls)},
            ground_truth=GroundTruth(
                is_malicious=(behavior_class == BehaviorClass.MALICIOUS),
                behavior_class=behavior_class,
            ),
        )


class InMemoryPublisher:
    """Records published events instead of sending them anywhere."""

    def __init__(self) -> None:
        self.published: list[RawEvent] = []

    async def publish(self, event: RawEvent) -> None:
        self.published.append(event)
