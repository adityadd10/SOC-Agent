"""Real per-source generator #6 of 8 (Module M14 — host/network sources).

Shaped like a typical unified firewall log entry (action, src/dst IP+port,
protocol, zone_from/zone_to, rule_name, byte counters) — the common-denominator
fields most firewall platforms (Palo Alto, pfSense, Cisco ASA) all emit in
some form, which is what Module M16's Network Activity mapper needs.
"""

from __future__ import annotations

import random

from soc_platform.events.domain.behavior_class import BehaviorClass
from soc_platform.events.domain.ground_truth import GroundTruth
from soc_platform.events.domain.raw_event import RawEvent
from soc_platform.events.domain.source_type import SourceType
from soc_platform.generator.domain.scenario_catalog import C2_COMMUNICATION
from soc_platform.generator.infrastructure.fixtures import (
    C2_DESTINATIONS,
    IDENTITY_POOL,
    Identity,
    business_hours_timestamp,
    home_ip_for,
    off_hours_timestamp,
)


class FirewallGenerator:
    """Implements domain.ports.SourceGenerator for SourceType.FIREWALL."""

    def __init__(self, seed: int | None = None) -> None:
        self._rng = random.Random(seed)

    def generate(self, behavior_class: BehaviorClass) -> RawEvent:
        if behavior_class == BehaviorClass.NORMAL:
            return self._normal()
        if behavior_class == BehaviorClass.SUSPICIOUS:
            return self._suspicious()
        return self._malicious()

    # --- shared helpers -----------------------------------------------

    def _identity(self) -> Identity:
        return self._rng.choice(IDENTITY_POOL)

    def _envelope(
        self,
        action: str,
        src_ip: str,
        src_port: int,
        dst_ip: str,
        dst_port: int,
        zone_from: str,
        zone_to: str,
        protocol: str = "tcp",
        rule_name: str = "allow-outbound-https",
        timestamp=None,
    ) -> dict:
        ts = timestamp or business_hours_timestamp(self._rng)
        return {
            "timestamp": ts.isoformat(),
            "action": action,
            "src_ip": src_ip,
            "src_port": src_port,
            "dst_ip": dst_ip,
            "dst_port": dst_port,
            "protocol": protocol,
            "zone_from": zone_from,
            "zone_to": zone_to,
            "bytes_sent": self._rng.randint(200, 50_000),
            "bytes_received": self._rng.randint(200, 200_000),
            "rule_name": rule_name,
        }

    # --- normal ---------------------------------------------------------

    def _normal(self) -> RawEvent:
        identity = self._identity()
        src_ip = home_ip_for(identity, self._rng)
        payload = self._envelope(
            action="allow",
            src_ip=src_ip,
            src_port=self._rng.randint(30000, 65000),
            dst_ip=f"142.250.{self._rng.randint(0, 255)}.{self._rng.randint(1, 254)}",
            dst_port=443,
            zone_from="internal",
            zone_to="external",
            rule_name="allow-outbound-https",
        )
        return RawEvent(
            source_type=SourceType.FIREWALL,
            raw_payload=payload,
            ground_truth=GroundTruth(is_malicious=False, behavior_class=BehaviorClass.NORMAL),
            partition_key=identity.user_id,
        )

    # --- suspicious -------------------------------------------------------

    def _suspicious(self) -> RawEvent:
        identity = self._identity()
        src_ip = home_ip_for(identity, self._rng)
        payload = self._envelope(
            action="deny",
            src_ip=src_ip,
            src_port=self._rng.randint(30000, 65000),
            dst_ip=f"10.0.{self._rng.randint(0, 255)}.{self._rng.randint(1, 254)}",
            dst_port=self._rng.choice([8080, 3389, 5900]),
            zone_from="internal",
            zone_to="internal",
            rule_name="default-deny",
        )
        return RawEvent(
            source_type=SourceType.FIREWALL,
            raw_payload=payload,
            ground_truth=GroundTruth(is_malicious=False, behavior_class=BehaviorClass.SUSPICIOUS),
            partition_key=identity.user_id,
        )

    # --- malicious --------------------------------------------------------

    def _malicious(self) -> RawEvent:
        identity = self._identity()
        src_ip = home_ip_for(identity, self._rng)
        dst_ip, dst_port, _description = self._rng.choice(C2_DESTINATIONS)

        payload = self._envelope(
            action="allow",  # the concerning case: it got through
            src_ip=src_ip,
            src_port=self._rng.randint(30000, 65000),
            dst_ip=dst_ip,
            dst_port=dst_port,
            zone_from="internal",
            zone_to="external",
            rule_name="allow-outbound-https",
            timestamp=off_hours_timestamp(self._rng),
        )

        return RawEvent(
            source_type=SourceType.FIREWALL,
            raw_payload=payload,
            ground_truth=GroundTruth(
                is_malicious=True,
                behavior_class=BehaviorClass.MALICIOUS,
                attack_technique=C2_COMMUNICATION.technique_ids[2].id,  # T1105
                scenario_id=C2_COMMUNICATION.scenario_id,
            ),
            partition_key=identity.user_id,
        )
