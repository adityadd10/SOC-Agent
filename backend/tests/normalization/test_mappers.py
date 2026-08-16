"""Feeds each mapper real output from its corresponding Module M13/M14
generator (not hand-built fixture payloads) — proves the generator and
mapper are actually compatible, not just that each independently does
something reasonable with data shaped how its author imagined.
"""

from __future__ import annotations

import pytest

from soc_platform.events.domain.behavior_class import BehaviorClass
from soc_platform.events.domain.normalized_event import EventStatus, Severity
from soc_platform.generator.infrastructure.aws_cloudtrail import AwsCloudTrailGenerator
from soc_platform.generator.infrastructure.azure_activity import AzureActivityGenerator
from soc_platform.generator.infrastructure.dns import DnsGenerator
from soc_platform.generator.infrastructure.firewall import FirewallGenerator
from soc_platform.generator.infrastructure.gcp_audit import GcpAuditGenerator
from soc_platform.generator.infrastructure.linux_syslog import LinuxSyslogGenerator
from soc_platform.generator.infrastructure.vpn import VpnGenerator
from soc_platform.generator.infrastructure.windows_event import WindowsEventGenerator
from soc_platform.normalization.infrastructure.aws_cloudtrail_mapper import AwsCloudTrailMapper
from soc_platform.normalization.infrastructure.azure_activity_mapper import AzureActivityMapper
from soc_platform.normalization.infrastructure.dns_mapper import DnsMapper
from soc_platform.normalization.infrastructure.firewall_mapper import FirewallMapper
from soc_platform.normalization.infrastructure.gcp_audit_mapper import GcpAuditMapper
from soc_platform.normalization.infrastructure.linux_syslog_mapper import LinuxSyslogMapper
from soc_platform.normalization.infrastructure.vpn_mapper import VpnMapper
from soc_platform.normalization.infrastructure.windows_event_mapper import WindowsEventMapper

GENERATOR_MAPPER_PAIRS = [
    (AwsCloudTrailGenerator, AwsCloudTrailMapper),
    (AzureActivityGenerator, AzureActivityMapper),
    (GcpAuditGenerator, GcpAuditMapper),
    (WindowsEventGenerator, WindowsEventMapper),
    (LinuxSyslogGenerator, LinuxSyslogMapper),
    (FirewallGenerator, FirewallMapper),
    (VpnGenerator, VpnMapper),
    (DnsGenerator, DnsMapper),
]


@pytest.mark.parametrize("generator_cls,mapper_cls", GENERATOR_MAPPER_PAIRS)
class TestMapperContract:
    """Every mapper must satisfy this regardless of source — the point of
    the SourceMapper port (normalization/domain/ports.py).
    """

    def test_maps_every_behavior_class_without_raising(self, generator_cls, mapper_cls) -> None:
        generator = generator_cls(seed=1)
        mapper = mapper_cls()
        for behavior in BehaviorClass:
            for _ in range(15):
                raw_event = generator.generate(behavior)
                normalized = mapper.map(raw_event)
                assert normalized.category
                assert normalized.class_name
                assert normalized.category_uid >= 0
                assert normalized.class_uid >= 0

    def test_raw_event_id_and_ground_truth_pass_through(self, generator_cls, mapper_cls) -> None:
        generator = generator_cls(seed=2)
        mapper = mapper_cls()
        raw_event = generator.generate(BehaviorClass.MALICIOUS)
        normalized = mapper.map(raw_event)
        assert normalized.raw_event_id == raw_event.event_id
        assert normalized.ground_truth == raw_event.ground_truth

    def test_dedup_key_is_populated_and_deterministic_for_same_input(
        self, generator_cls, mapper_cls
    ) -> None:
        generator = generator_cls(seed=3)
        mapper = mapper_cls()
        raw_event = generator.generate(BehaviorClass.NORMAL)
        first = mapper.map(raw_event)
        second = mapper.map(raw_event)  # same raw_event, mapped twice
        assert first.dedup_key is not None
        assert len(first.dedup_key) == 64
        assert first.dedup_key == second.dedup_key

    def test_to_dict_round_trips(self, generator_cls, mapper_cls) -> None:
        generator = generator_cls(seed=4)
        mapper = mapper_cls()
        raw_event = generator.generate(BehaviorClass.SUSPICIOUS)
        normalized = mapper.map(raw_event)
        d = normalized.to_dict()
        assert d["category"] == normalized.category
        assert d["_synthetic_ground_truth"]["behavior_class"] == "suspicious"

    def test_never_reads_ground_truth_to_decide_mapping(self, generator_cls, mapper_cls) -> None:
        """The isolation rule from docs/architecture/03-event-schemas.md §4:
        strip ground_truth from a copy of the raw event and confirm mapping
        the *payload* alone still succeeds and produces the same category/
        class/activity — proving severity/classification logic never
        actually depended on the field it's not supposed to read.
        """
        import dataclasses

        generator = generator_cls(seed=5)
        mapper = mapper_cls()
        raw_event = generator.generate(BehaviorClass.MALICIOUS)
        stripped = dataclasses.replace(raw_event, ground_truth=None)

        with_gt = mapper.map(raw_event)
        without_gt = mapper.map(stripped)

        assert with_gt.category == without_gt.category
        assert with_gt.class_name == without_gt.class_name
        assert with_gt.activity_name == without_gt.activity_name
        assert with_gt.severity == without_gt.severity


class TestKnownSeverityRules:
    """Spot-checks the deterministic, rule-based severity assignments that
    matter most — the concrete mechanism behind "never trust the LLM alone"
    starting at normalization, before any agent exists.
    """

    def test_aws_logging_disabled_is_always_high(self) -> None:
        generator = AwsCloudTrailGenerator(seed=42)
        mapper = AwsCloudTrailMapper()
        found = False
        for _ in range(60):
            raw_event = generator.generate(BehaviorClass.MALICIOUS)
            if raw_event.raw_payload.get("eventName") in {"StopLogging", "DeleteTrail"}:
                normalized = mapper.map(raw_event)
                assert normalized.severity == Severity.HIGH
                found = True
        assert found

    def test_windows_audit_log_cleared_is_always_high(self) -> None:
        generator = WindowsEventGenerator(seed=99)
        mapper = WindowsEventMapper()
        found = False
        for _ in range(60):
            raw_event = generator.generate(BehaviorClass.MALICIOUS)
            if raw_event.raw_payload.get("EventID") == 1102:
                normalized = mapper.map(raw_event)
                assert normalized.severity == Severity.HIGH
                found = True
        assert found

    def test_windows_logon_failure_maps_to_failure_status(self) -> None:
        generator = WindowsEventGenerator(seed=2)
        mapper = WindowsEventMapper()
        raw_event = generator.generate(BehaviorClass.SUSPICIOUS)
        # seed=2's suspicious draws include a logon_failure template; find one.
        for _ in range(30):
            if raw_event.raw_payload.get("EventID") == 4625:
                normalized = mapper.map(raw_event)
                assert normalized.status == EventStatus.FAILURE
                assert normalized.activity_name == "logon_failed"
                return
            raw_event = generator.generate(BehaviorClass.SUSPICIOUS)
        pytest.skip("EventID 4625 not sampled in 30 tries")

    def test_firewall_denied_connection_is_lower_severity_than_allowed_unusual_port(self) -> None:
        mapper = FirewallMapper()
        generator = FirewallGenerator(seed=1)
        denied = generator.generate(BehaviorClass.SUSPICIOUS)  # always "deny" template
        allowed_unusual = generator.generate(BehaviorClass.MALICIOUS)  # C2 port, "allow"

        denied_normalized = mapper.map(denied)
        allowed_normalized = mapper.map(allowed_unusual)

        assert denied_normalized.severity == Severity.LOW
        assert allowed_normalized.severity == Severity.MEDIUM

    def test_windows_actor_for_logon_is_target_not_subject(self) -> None:
        """The bug this guards against: mapping a logon event's actor to the
        machine account (SubjectUserName) instead of the person logging in
        (TargetUserName) would silently break every downstream correlation
        keyed on username.
        """
        generator = WindowsEventGenerator(seed=7)
        mapper = WindowsEventMapper()
        for _ in range(30):
            raw_event = generator.generate(BehaviorClass.NORMAL)
            if raw_event.raw_payload.get("EventID") == 4624:
                normalized = mapper.map(raw_event)
                assert (
                    normalized.actor.username
                    == raw_event.raw_payload["EventData"]["TargetUserName"]
                )
                assert (
                    normalized.actor.username
                    != raw_event.raw_payload["EventData"]["SubjectUserName"]
                )
                return
        pytest.skip("EventID 4624 not sampled in 30 tries")
