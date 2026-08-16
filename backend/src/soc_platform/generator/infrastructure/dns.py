"""Real per-source generator #8 of 8 (Module M14 — host/network sources, the
last one). All 8 v1 sources are real as of this file.

Shaped like a resolver query log entry (client_ip, query_name, query_type,
response_code, answers) — what a DNS server's query log or a DNS security
product (e.g. a resolver-side logging proxy) would emit.
"""

from __future__ import annotations

import random

from soc_platform.events.domain.behavior_class import BehaviorClass
from soc_platform.events.domain.ground_truth import GroundTruth
from soc_platform.events.domain.raw_event import RawEvent
from soc_platform.events.domain.source_type import SourceType
from soc_platform.generator.domain.scenario_catalog import C2_COMMUNICATION
from soc_platform.generator.infrastructure.fixtures import (
    IDENTITY_POOL,
    MALICIOUS_DOMAINS,
    NORMAL_DOMAINS,
    Identity,
    business_hours_timestamp,
    home_ip_for,
    off_hours_timestamp,
)


class DnsGenerator:
    """Implements domain.ports.SourceGenerator for SourceType.DNS."""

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
        client_ip: str,
        query_name: str,
        query_type: str,
        response_code: str,
        answers: list[str],
        timestamp=None,
    ) -> dict:
        ts = timestamp or business_hours_timestamp(self._rng)
        return {
            "timestamp": ts.isoformat(),
            "client_ip": client_ip,
            "query_name": query_name,
            "query_type": query_type,
            "response_code": response_code,
            "answers": answers,
        }

    # --- normal ---------------------------------------------------------

    def _normal(self) -> RawEvent:
        identity = self._identity()
        domain = self._rng.choice(NORMAL_DOMAINS)
        payload = self._envelope(
            client_ip=home_ip_for(identity, self._rng),
            query_name=domain,
            query_type="A",
            response_code="NOERROR",
            answers=[f"142.250.{self._rng.randint(0, 255)}.{self._rng.randint(1, 254)}"],
        )
        return RawEvent(
            source_type=SourceType.DNS,
            raw_payload=payload,
            ground_truth=GroundTruth(is_malicious=False, behavior_class=BehaviorClass.NORMAL),
            partition_key=identity.user_id,
        )

    # --- suspicious -------------------------------------------------------

    def _suspicious(self) -> RawEvent:
        identity = self._identity()
        # A typo/expired-domain-shaped query that just doesn't resolve —
        # ambiguous on its own, unlike the confirmed-bad domains in _malicious.
        base = self._rng.choice(NORMAL_DOMAINS).split(".")[0]
        typo_domain = f"{base}-{self._rng.randint(1, 99)}.net"
        payload = self._envelope(
            client_ip=home_ip_for(identity, self._rng),
            query_name=typo_domain,
            query_type="A",
            response_code="NXDOMAIN",
            answers=[],
        )
        return RawEvent(
            source_type=SourceType.DNS,
            raw_payload=payload,
            ground_truth=GroundTruth(is_malicious=False, behavior_class=BehaviorClass.SUSPICIOUS),
            partition_key=identity.user_id,
        )

    # --- malicious --------------------------------------------------------

    def _malicious(self) -> RawEvent:
        identity = self._identity()
        domain = self._rng.choice(MALICIOUS_DOMAINS)
        query_type = self._rng.choice(["A", "TXT"])  # TXT: a common DNS-tunneling shape
        payload = self._envelope(
            client_ip=home_ip_for(identity, self._rng),
            query_name=domain,
            query_type=query_type,
            response_code="NOERROR",
            answers=(
                [f"185.220.{self._rng.randint(100, 110)}.{self._rng.randint(1, 254)}"]
                if query_type == "A"
                else ["v=spf-payload-chunk-" + str(self._rng.randint(1000, 9999))]
            ),
            timestamp=off_hours_timestamp(self._rng),
        )

        return RawEvent(
            source_type=SourceType.DNS,
            raw_payload=payload,
            ground_truth=GroundTruth(
                is_malicious=True,
                behavior_class=BehaviorClass.MALICIOUS,
                attack_technique=C2_COMMUNICATION.technique_ids[1].id,  # T1071.004
                scenario_id=C2_COMMUNICATION.scenario_id,
            ),
            partition_key=identity.user_id,
        )
