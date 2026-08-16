"""Unit tests for the 5 remaining generators (Module M14). No infra needed —
pure Python, matching docs/architecture/02-folder-structure.md §5.
"""

from __future__ import annotations

import pytest

from soc_platform.events.domain.behavior_class import BehaviorClass
from soc_platform.events.domain.source_type import SourceType
from soc_platform.generator.infrastructure.dns import DnsGenerator
from soc_platform.generator.infrastructure.firewall import FirewallGenerator
from soc_platform.generator.infrastructure.linux_syslog import LinuxSyslogGenerator
from soc_platform.generator.infrastructure.vpn import VpnGenerator
from soc_platform.generator.infrastructure.windows_event import WindowsEventGenerator
from soc_platform.shared_kernel.domain.value_objects import MitreTechniqueId

GENERATORS = [
    (WindowsEventGenerator, SourceType.WINDOWS_EVENT),
    (LinuxSyslogGenerator, SourceType.LINUX_SYSLOG),
    (FirewallGenerator, SourceType.FIREWALL),
    (VpnGenerator, SourceType.VPN),
    (DnsGenerator, SourceType.DNS),
]


@pytest.mark.parametrize("generator_cls,source_type", GENERATORS)
class TestCommonGeneratorContract:
    """Same contract every M13 generator satisfies — the point of the
    SourceGenerator port (domain/ports.py) is that this test class doesn't
    care which generator it's exercising.
    """

    def test_produces_correct_source_type(self, generator_cls, source_type) -> None:
        gen = generator_cls(seed=1)
        event = gen.generate(BehaviorClass.NORMAL)
        assert event.source_type == source_type

    def test_normal_events_are_not_malicious(self, generator_cls, source_type) -> None:
        gen = generator_cls(seed=1)
        for _ in range(20):
            event = gen.generate(BehaviorClass.NORMAL)
            assert event.ground_truth.is_malicious is False
            assert event.ground_truth.behavior_class == BehaviorClass.NORMAL
            assert event.ground_truth.attack_technique is None

    def test_suspicious_events_are_not_marked_malicious(self, generator_cls, source_type) -> None:
        gen = generator_cls(seed=2)
        for _ in range(20):
            event = gen.generate(BehaviorClass.SUSPICIOUS)
            assert event.ground_truth.is_malicious is False
            assert event.ground_truth.behavior_class == BehaviorClass.SUSPICIOUS

    def test_malicious_events_have_valid_technique_and_scenario(
        self, generator_cls, source_type
    ) -> None:
        gen = generator_cls(seed=3)
        for _ in range(30):
            event = gen.generate(BehaviorClass.MALICIOUS)
            gt = event.ground_truth
            assert gt.is_malicious is True
            assert gt.attack_technique is not None
            MitreTechniqueId(gt.attack_technique)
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
        for a, b in zip(events_a, events_b, strict=True):
            assert a.raw_payload == b.raw_payload
            assert a.ground_truth == b.ground_truth


class TestWindowsEventShape:
    def test_normal_and_malicious_use_real_event_ids(self) -> None:
        gen = WindowsEventGenerator(seed=1)
        valid_ids = {1102, 4624, 4625, 4672, 4688, 4720, 4732}
        for behavior in BehaviorClass:
            for _ in range(10):
                event = gen.generate(behavior)
                assert event.raw_payload["EventID"] in valid_ids

    def test_logging_disabled_is_event_1102(self) -> None:
        gen = WindowsEventGenerator(seed=99)
        found = False
        for _ in range(60):
            event = gen.generate(BehaviorClass.MALICIOUS)
            if event.ground_truth.scenario_id == "logging_disabled":
                assert event.raw_payload["EventID"] == 1102
                found = True
        assert found


class TestLinuxSyslogShape:
    def test_payload_has_syslog_fields(self) -> None:
        gen = LinuxSyslogGenerator(seed=1)
        event = gen.generate(BehaviorClass.NORMAL)
        for field in ("timestamp", "host", "process", "pid", "message", "facility"):
            assert field in event.raw_payload

    def test_brute_force_uses_sshd_failed_password(self) -> None:
        gen = LinuxSyslogGenerator(seed=5)
        found = False
        for _ in range(60):
            event = gen.generate(BehaviorClass.MALICIOUS)
            if event.ground_truth.scenario_id == "brute_force_authentication":
                assert event.raw_payload["process"] == "sshd"
                assert "Failed password" in event.raw_payload["message"]
                found = True
        assert found


class TestFirewallShape:
    def test_normal_events_are_allowed_https(self) -> None:
        gen = FirewallGenerator(seed=1)
        event = gen.generate(BehaviorClass.NORMAL)
        assert event.raw_payload["action"] == "allow"
        assert event.raw_payload["dst_port"] == 443

    def test_malicious_events_reach_c2_destination(self) -> None:
        gen = FirewallGenerator(seed=1)
        event = gen.generate(BehaviorClass.MALICIOUS)
        assert event.raw_payload["action"] == "allow"
        assert event.ground_truth.scenario_id == "c2_communication"
        c2_ips = {"185.220.101.47", "45.155.205.233", "94.156.35.10"}
        assert event.raw_payload["dst_ip"] in c2_ips


class TestVpnShape:
    def test_normal_events_are_connect_or_disconnect(self) -> None:
        gen = VpnGenerator(seed=1)
        for _ in range(10):
            event = gen.generate(BehaviorClass.NORMAL)
            assert event.raw_payload["event"] in {"connect", "disconnect"}

    def test_malicious_scenario_is_travel_or_brute_force(self) -> None:
        gen = VpnGenerator(seed=1)
        for _ in range(20):
            event = gen.generate(BehaviorClass.MALICIOUS)
            assert event.ground_truth.scenario_id in {
                "impossible_travel_login",
                "brute_force_authentication",
            }


class TestDnsShape:
    def test_normal_queries_resolve_cleanly(self) -> None:
        gen = DnsGenerator(seed=1)
        event = gen.generate(BehaviorClass.NORMAL)
        assert event.raw_payload["response_code"] == "NOERROR"
        assert event.raw_payload["answers"]

    def test_malicious_queries_target_known_bad_domains(self) -> None:
        gen = DnsGenerator(seed=1)
        malicious_domains = {
            "xk29fj2md.top",
            "qw8n2z-update.info",
            "secure-login-verify.xyz",
            "cdn-assets-sync.click",
        }
        event = gen.generate(BehaviorClass.MALICIOUS)
        assert event.raw_payload["query_name"] in malicious_domains
        assert event.ground_truth.scenario_id == "c2_communication"
