import pytest

from soc_platform.events.domain.behavior_class import BehaviorClass
from soc_platform.events.domain.ground_truth import GroundTruth
from soc_platform.events.domain.raw_event import RawEvent
from soc_platform.events.domain.source_type import SourceType
from soc_platform.shared_kernel.domain.value_objects import DomainValueError


class TestSourceType:
    def test_topic_name_matches_kafka_contract(self) -> None:
        # Matches docs/architecture/07-kafka-api-contract.md §1 exactly.
        assert SourceType.AWS_CLOUDTRAIL.topic_name == "raw.aws_cloudtrail"
        assert SourceType.DNS.topic_name == "raw.dns"

    def test_all_eight_v1_sources_present(self) -> None:
        values = {s.value for s in SourceType}
        assert values == {
            "aws_cloudtrail",
            "azure_activity",
            "gcp_audit",
            "windows_event",
            "linux_syslog",
            "firewall",
            "vpn",
            "dns",
        }


class TestRawEvent:
    def test_rejects_empty_payload(self) -> None:
        with pytest.raises(DomainValueError):
            RawEvent(source_type=SourceType.DNS, raw_payload={})

    def test_envelope_shape_matches_schema(self) -> None:
        gt = GroundTruth(
            is_malicious=True,
            behavior_class=BehaviorClass.MALICIOUS,
            attack_technique="T1078",
            scenario_id="credential_stuffing_01",
        )
        event = RawEvent(
            source_type=SourceType.AWS_CLOUDTRAIL,
            raw_payload={"eventName": "ConsoleLogin"},
            ground_truth=gt,
            partition_key="user-123",
        )
        envelope = event.to_envelope_dict()

        # Exact field set from docs/architecture/03-event-schemas.md §1.
        assert set(envelope.keys()) == {
            "event_id",
            "source_type",
            "ingestion_ts",
            "raw_payload",
            "_synthetic_ground_truth",
        }
        assert envelope["source_type"] == "aws_cloudtrail"
        assert envelope["raw_payload"] == {"eventName": "ConsoleLogin"}
        assert envelope["_synthetic_ground_truth"] == {
            "is_malicious": True,
            "attack_technique": "T1078",
            "scenario_id": "credential_stuffing_01",
            "behavior_class": "malicious",
        }

    def test_ground_truth_none_when_not_provided(self) -> None:
        event = RawEvent(source_type=SourceType.DNS, raw_payload={"query": "example.com"})
        assert event.to_envelope_dict()["_synthetic_ground_truth"] is None

    def test_event_ids_are_unique(self) -> None:
        e1 = RawEvent(source_type=SourceType.DNS, raw_payload={"a": 1})
        e2 = RawEvent(source_type=SourceType.DNS, raw_payload={"a": 1})
        assert e1.event_id != e2.event_id
