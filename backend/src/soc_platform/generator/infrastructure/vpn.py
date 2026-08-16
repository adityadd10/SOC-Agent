"""Real per-source generator #7 of 8 (Module M14 — host/network sources).

Shaped like a typical VPN gateway log (Cisco AnyConnect / GlobalProtect style):
connect/disconnect/auth_failed events with client IP, assigned tunnel IP, and
session duration. Per docs/architecture/03-event-schemas.md §3, VPN is both
an Authentication event (the connect/auth_failed) and a Network Activity event
(the resulting tunnel) — this generator produces the authentication side,
which is where the interesting behavior-class signal actually lives.
"""

from __future__ import annotations

import random

from soc_platform.events.domain.behavior_class import BehaviorClass
from soc_platform.events.domain.ground_truth import GroundTruth
from soc_platform.events.domain.raw_event import RawEvent
from soc_platform.events.domain.source_type import SourceType
from soc_platform.generator.domain.scenario_catalog import (
    BRUTE_FORCE_AUTHENTICATION,
    IMPOSSIBLE_TRAVEL_LOGIN,
)
from soc_platform.generator.infrastructure.fixtures import (
    IDENTITY_POOL,
    Identity,
    business_hours_timestamp,
    home_ip_for,
    off_hours_timestamp,
    suspicious_ip_for,
)


class VpnGenerator:
    """Implements domain.ports.SourceGenerator for SourceType.VPN."""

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
        identity: Identity,
        event: str,
        client_ip: str,
        timestamp=None,
        **extra,
    ) -> dict:
        ts = timestamp or business_hours_timestamp(self._rng)
        payload = {
            "timestamp": ts.isoformat(),
            "event": event,
            "username": identity.username,
            "client_ip": client_ip,
            "vpn_gateway": "vpn01.corp.local",
        }
        payload.update(extra)
        return payload

    # --- normal ---------------------------------------------------------

    def _normal(self) -> RawEvent:
        identity = self._identity()
        template = self._rng.choice(["connect", "disconnect"])
        client_ip = home_ip_for(identity, self._rng)

        if template == "connect":
            payload = self._envelope(
                identity,
                "connect",
                client_ip,
                assigned_ip=f"10.8.0.{self._rng.randint(2, 254)}",
            )
        else:
            payload = self._envelope(
                identity,
                "disconnect",
                client_ip,
                duration_seconds=self._rng.randint(1800, 28800),
                bytes_sent=self._rng.randint(10_000, 5_000_000),
                bytes_received=self._rng.randint(10_000, 20_000_000),
            )

        return RawEvent(
            source_type=SourceType.VPN,
            raw_payload=payload,
            ground_truth=GroundTruth(is_malicious=False, behavior_class=BehaviorClass.NORMAL),
            partition_key=identity.user_id,
        )

    # --- suspicious -------------------------------------------------------

    def _suspicious(self) -> RawEvent:
        identity = self._identity()
        template = self._rng.choice(["auth_failed", "off_hours_connect"])
        client_ip = home_ip_for(identity, self._rng)

        if template == "auth_failed":
            payload = self._envelope(identity, "auth_failed", client_ip, reason="invalid_password")
        else:
            payload = self._envelope(
                identity,
                "connect",
                client_ip,
                assigned_ip=f"10.8.0.{self._rng.randint(2, 254)}",
                timestamp=off_hours_timestamp(self._rng),
            )

        return RawEvent(
            source_type=SourceType.VPN,
            raw_payload=payload,
            ground_truth=GroundTruth(is_malicious=False, behavior_class=BehaviorClass.SUSPICIOUS),
            partition_key=identity.user_id,
        )

    # --- malicious --------------------------------------------------------

    def _malicious(self) -> RawEvent:
        identity = self._identity()
        scenario = self._rng.choice([IMPOSSIBLE_TRAVEL_LOGIN, BRUTE_FORCE_AUTHENTICATION])
        ts = off_hours_timestamp(self._rng)

        if scenario is IMPOSSIBLE_TRAVEL_LOGIN:
            client_ip = suspicious_ip_for(identity, self._rng)
            payload = self._envelope(
                identity,
                "connect",
                client_ip,
                assigned_ip=f"10.8.0.{self._rng.randint(2, 254)}",
                timestamp=ts,
            )
            technique = scenario.technique_ids[1].id  # T1078.004
        else:
            client_ip = suspicious_ip_for(identity, self._rng)
            payload = self._envelope(
                identity, "auth_failed", client_ip, reason="invalid_password", timestamp=ts
            )
            technique = scenario.technique_ids[1].id  # T1110.001

        return RawEvent(
            source_type=SourceType.VPN,
            raw_payload=payload,
            ground_truth=GroundTruth(
                is_malicious=True,
                behavior_class=BehaviorClass.MALICIOUS,
                attack_technique=technique,
                scenario_id=scenario.scenario_id,
            ),
            partition_key=identity.user_id,
        )
