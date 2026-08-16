"""Maps `raw.firewall` payloads to NormalizedEvent.

Deliberately does **not** try to recognize "known-bad" destination IPs here —
that's threat-intel correlation, explicitly Layer 4's job (Context Engine,
Module M19), not normalization's. This mapper only assigns severity from
structural signals available at normalization time (allowed vs. denied,
standard vs. non-standard destination port); a real IOC match happens later,
with a real (if mocked-in-v1) threat intel feed, not a hardcoded IP list here.
"""

from __future__ import annotations

from soc_platform.events.domain.normalized_event import (
    Actor,
    EventStatus,
    NetworkEndpoint,
    NormalizedEvent,
    Observable,
    Severity,
)
from soc_platform.events.domain.raw_event import RawEvent
from soc_platform.normalization.domain.dedup import compute_dedup_key
from soc_platform.normalization.infrastructure._util import parse_iso
from soc_platform.normalization.infrastructure.ocsf_classes import NETWORK_ACTIVITY

_STANDARD_PORTS = {80, 443, 53, 22}


class FirewallMapper:
    def map(self, raw_event: RawEvent) -> NormalizedEvent:
        p = raw_event.raw_payload
        time = parse_iso(p["timestamp"])
        allowed = p["action"] == "allow"
        dst_port = p.get("dst_port")

        if not allowed:
            severity = Severity.LOW
        elif dst_port not in _STANDARD_PORTS:
            severity = Severity.MEDIUM
        else:
            severity = Severity.INFORMATIONAL

        src_endpoint = NetworkEndpoint(ip=p.get("src_ip"), port=p.get("src_port"))
        dst_endpoint = NetworkEndpoint(ip=p.get("dst_ip"), port=dst_port)
        actor = Actor(source_ip=p.get("src_ip"))
        entity_id = f"{p.get('src_ip')}:{p.get('dst_ip')}:{dst_port}"
        activity = "connection_allowed" if allowed else "connection_denied"

        return NormalizedEvent(
            raw_event_id=raw_event.event_id,
            category=NETWORK_ACTIVITY.category,
            category_uid=NETWORK_ACTIVITY.category_uid,
            class_name=NETWORK_ACTIVITY.class_name,
            class_uid=NETWORK_ACTIVITY.class_uid,
            activity_name=activity,
            time=time,
            ingested_at=raw_event.ingestion_ts,
            severity=severity,
            status=EventStatus.SUCCESS if allowed else EventStatus.FAILURE,
            message=f"{p.get('action')}: {p.get('src_ip')} -> {p.get('dst_ip')}:{dst_port}",
            actor=actor,
            src_endpoint=src_endpoint,
            dst_endpoint=dst_endpoint,
            observables=(
                Observable(type="ip", value=p.get("src_ip")),
                Observable(type="ip", value=p.get("dst_ip")),
            ),
            unmapped={
                k: v
                for k, v in p.items()
                if k not in {"timestamp", "action", "src_ip", "dst_ip", "dst_port"}
            },
            ground_truth=raw_event.ground_truth,
            dedup_key=compute_dedup_key(raw_event.source_type, entity_id, activity, time),
        )
