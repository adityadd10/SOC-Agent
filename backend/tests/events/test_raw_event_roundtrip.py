"""RawEvent.to_envelope_dict()/from_envelope_dict() round-trip — the exact
wire round-trip Module M17's normalization consumer relies on when it
reconstructs a RawEvent from what a `raw.*` topic delivers.
"""

from __future__ import annotations

import json

from soc_platform.events.domain.behavior_class import BehaviorClass
from soc_platform.events.domain.ground_truth import GroundTruth
from soc_platform.events.domain.raw_event import RawEvent
from soc_platform.events.domain.source_type import SourceType


class TestRawEventRoundTrip:
    def test_round_trips_with_ground_truth(self) -> None:
        original = RawEvent(
            source_type=SourceType.AWS_CLOUDTRAIL,
            raw_payload={"eventName": "ConsoleLogin"},
            ground_truth=GroundTruth(
                is_malicious=True,
                behavior_class=BehaviorClass.MALICIOUS,
                attack_technique="T1078",
                scenario_id="credential_stuffing_01",
            ),
            partition_key="user-123",
        )

        # Through JSON too, not just dict->dict — this is the real path a
        # Kafka message takes (aiokafka value_deserializer/consumer).
        wire = json.loads(json.dumps(original.to_envelope_dict()))
        reconstructed = RawEvent.from_envelope_dict(wire)

        assert reconstructed.event_id == original.event_id
        assert reconstructed.source_type == original.source_type
        assert reconstructed.ingestion_ts == original.ingestion_ts
        assert reconstructed.raw_payload == original.raw_payload
        assert reconstructed.ground_truth == original.ground_truth
        # partition_key is a producer-only hint, deliberately not round-tripped.
        assert reconstructed.partition_key is None

    def test_round_trips_without_ground_truth(self) -> None:
        original = RawEvent(source_type=SourceType.DNS, raw_payload={"query": "example.com"})

        wire = json.loads(json.dumps(original.to_envelope_dict()))
        reconstructed = RawEvent.from_envelope_dict(wire)

        assert reconstructed.ground_truth is None
        assert reconstructed.raw_payload == original.raw_payload
