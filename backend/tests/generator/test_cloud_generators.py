"""Unit tests for the 3 real cloud generators (Module M13). No infra needed —
pure Python, matching docs/architecture/02-folder-structure.md §5.
"""

from __future__ import annotations

import pytest

from soc_platform.events.domain.behavior_class import BehaviorClass
from soc_platform.events.domain.source_type import SourceType
from soc_platform.generator.infrastructure.aws_cloudtrail import AwsCloudTrailGenerator
from soc_platform.generator.infrastructure.azure_activity import AzureActivityGenerator
from soc_platform.generator.infrastructure.gcp_audit import GcpAuditGenerator
from soc_platform.shared_kernel.domain.value_objects import MitreTechniqueId

GENERATORS = [
    (AwsCloudTrailGenerator, SourceType.AWS_CLOUDTRAIL),
    (AzureActivityGenerator, SourceType.AZURE_ACTIVITY),
    (GcpAuditGenerator, SourceType.GCP_AUDIT),
]


@pytest.mark.parametrize("generator_cls,source_type", GENERATORS)
class TestCommonGeneratorContract:
    """Every SourceGenerator implementation must satisfy these regardless of
    what its payload looks like internally — the contract from domain/ports.py.
    """

    def test_produces_correct_source_type(self, generator_cls, source_type) -> None:
        gen = generator_cls(seed=1)
        event = gen.generate(BehaviorClass.NORMAL)
        assert event.source_type == source_type

    def test_normal_events_are_not_malicious(self, generator_cls, source_type) -> None:
        gen = generator_cls(seed=1)
        for _ in range(20):
            event = gen.generate(BehaviorClass.NORMAL)
            assert event.ground_truth is not None
            assert event.ground_truth.is_malicious is False
            assert event.ground_truth.behavior_class == BehaviorClass.NORMAL
            assert event.ground_truth.attack_technique is None

    def test_suspicious_events_are_not_marked_malicious(self, generator_cls, source_type) -> None:
        gen = generator_cls(seed=2)
        for _ in range(20):
            event = gen.generate(BehaviorClass.SUSPICIOUS)
            assert event.ground_truth is not None
            assert event.ground_truth.is_malicious is False
            assert event.ground_truth.behavior_class == BehaviorClass.SUSPICIOUS

    def test_malicious_events_have_valid_technique_and_scenario(
        self, generator_cls, source_type
    ) -> None:
        gen = generator_cls(seed=3)
        for _ in range(30):
            event = gen.generate(BehaviorClass.MALICIOUS)
            gt = event.ground_truth
            assert gt is not None
            assert gt.is_malicious is True
            assert gt.behavior_class == BehaviorClass.MALICIOUS
            assert gt.attack_technique is not None
            MitreTechniqueId(gt.attack_technique)  # raises if malformed
            assert gt.scenario_id is not None

    def test_partition_key_always_set(self, generator_cls, source_type) -> None:
        gen = generator_cls(seed=4)
        for behavior in BehaviorClass:
            event = gen.generate(behavior)
            assert event.partition_key is not None

    def test_reproducible_with_same_seed(self, generator_cls, source_type) -> None:
        gen_a = generator_cls(seed=123)
        gen_b = generator_cls(seed=123)
        events_a = [gen_a.generate(BehaviorClass.MALICIOUS) for _ in range(10)]
        events_b = [gen_b.generate(BehaviorClass.MALICIOUS) for _ in range(10)]
        # Compare payload + ground truth (not event_id/ingestion_ts, which are
        # randomized/time-based independently of the seeded rng by design).
        for a, b in zip(events_a, events_b, strict=True):
            assert a.raw_payload == b.raw_payload
            assert a.ground_truth == b.ground_truth

    def test_envelope_round_trips_to_dict(self, generator_cls, source_type) -> None:
        gen = generator_cls(seed=5)
        event = gen.generate(BehaviorClass.NORMAL)
        envelope = event.to_envelope_dict()
        assert envelope["source_type"] == source_type.value
        assert envelope["raw_payload"] == event.raw_payload


class TestAwsCloudTrailShape:
    def test_normal_payload_has_cloudtrail_fields(self) -> None:
        gen = AwsCloudTrailGenerator(seed=1)
        event = gen.generate(BehaviorClass.NORMAL)
        payload = event.raw_payload
        assert "userIdentity" in payload
        assert "eventName" in payload
        assert "eventSource" in payload
        assert payload["userIdentity"]["arn"].startswith("arn:aws:iam::")

    def test_logging_disabled_scenario_targets_cloudtrail_service(self) -> None:
        gen = AwsCloudTrailGenerator(seed=42)
        found = False
        for _ in range(50):
            event = gen.generate(BehaviorClass.MALICIOUS)
            if event.ground_truth.scenario_id == "logging_disabled":
                assert event.raw_payload["eventSource"] == "cloudtrail.amazonaws.com"
                assert event.raw_payload["eventName"] in {"StopLogging", "DeleteTrail"}
                found = True
        assert found, "logging_disabled scenario never sampled in 50 tries — check the weighting"


class TestAzureActivityShape:
    def test_signin_events_use_signin_schema(self) -> None:
        gen = AzureActivityGenerator(seed=1)
        found_signin = False
        for _ in range(30):
            event = gen.generate(BehaviorClass.NORMAL)
            if "userPrincipalName" in event.raw_payload:
                assert "ipAddress" in event.raw_payload
                assert "status" in event.raw_payload
                found_signin = True
        assert found_signin

    def test_activity_events_use_activity_log_schema(self) -> None:
        gen = AzureActivityGenerator(seed=1)
        found_activity = False
        for _ in range(30):
            event = gen.generate(BehaviorClass.NORMAL)
            if "operationName" in event.raw_payload:
                assert "callerIpAddress" in event.raw_payload
                assert "subscriptionId" in event.raw_payload
                found_activity = True
        assert found_activity

    def test_impossible_travel_uses_foreign_country(self) -> None:
        gen = AzureActivityGenerator(seed=7)
        for _ in range(50):
            event = gen.generate(BehaviorClass.MALICIOUS)
            if event.ground_truth.scenario_id == "impossible_travel_login":
                assert event.raw_payload["location"]["countryOrRegion"] in {
                    "RU",
                    "KP",
                    "IR",
                    "RO",
                    "VN",
                }
                return
        pytest.fail("impossible_travel_login scenario never sampled in 50 tries")


class TestGcpAuditShape:
    def test_normal_payload_has_proto_payload_fields(self) -> None:
        gen = GcpAuditGenerator(seed=1)
        event = gen.generate(BehaviorClass.NORMAL)
        payload = event.raw_payload
        assert "protoPayload" in payload
        assert "methodName" in payload["protoPayload"]
        assert "serviceName" in payload["protoPayload"]
        assert payload["resource"]["labels"]["project_id"]

    def test_privilege_escalation_uses_set_iam_policy(self) -> None:
        gen = GcpAuditGenerator(seed=13)
        found = False
        for _ in range(50):
            event = gen.generate(BehaviorClass.MALICIOUS)
            if event.ground_truth.scenario_id == "privilege_escalation_via_policy":
                assert event.raw_payload["protoPayload"]["methodName"] == "SetIamPolicy"
                found = True
        assert found
