"""Maps `raw.vpn` payloads to NormalizedEvent. Per
docs/architecture/03-event-schemas.md §3: connect/auth_failed are
Authentication events (that's where the interesting signal lives — see
generator/infrastructure/vpn.py's docstring); disconnect is Tunnel Activity.
"""

from __future__ import annotations

from soc_platform.events.domain.normalized_event import (
    Actor,
    EventStatus,
    NormalizedEvent,
    Observable,
    Severity,
)
from soc_platform.events.domain.raw_event import RawEvent
from soc_platform.normalization.domain.dedup import compute_dedup_key
from soc_platform.normalization.infrastructure._util import parse_iso
from soc_platform.normalization.infrastructure.ocsf_classes import AUTHENTICATION, TUNNEL_ACTIVITY


class VpnMapper:
    def map(self, raw_event: RawEvent) -> NormalizedEvent:
        p = raw_event.raw_payload
        time = parse_iso(p["timestamp"])
        actor = Actor(username=p.get("username"), source_ip=p.get("client_ip"))
        entity_id = actor.username or "unknown"
        event = p["event"]

        if event == "connect":
            ocsf, activity, status, severity = (
                AUTHENTICATION,
                "vpn_connect",
                EventStatus.SUCCESS,
                Severity.INFORMATIONAL,
            )
        elif event == "auth_failed":
            ocsf, activity, status, severity = (
                AUTHENTICATION,
                "vpn_auth_failed",
                EventStatus.FAILURE,
                Severity.MEDIUM,
            )
        else:  # disconnect
            ocsf, activity, status, severity = (
                TUNNEL_ACTIVITY,
                "vpn_disconnect",
                EventStatus.SUCCESS,
                Severity.INFORMATIONAL,
            )

        return NormalizedEvent(
            raw_event_id=raw_event.event_id,
            category=ocsf.category,
            category_uid=ocsf.category_uid,
            class_name=ocsf.class_name,
            class_uid=ocsf.class_uid,
            activity_name=activity,
            time=time,
            ingested_at=raw_event.ingestion_ts,
            severity=severity,
            status=status,
            message=f"VPN {event} for {actor.username} from {actor.source_ip}",
            actor=actor,
            observables=(Observable(type="ip", value=actor.source_ip),) if actor.source_ip else (),
            unmapped={
                k: v
                for k, v in p.items()
                if k not in {"timestamp", "event", "username", "client_ip"}
            },
            ground_truth=raw_event.ground_truth,
            dedup_key=compute_dedup_key(raw_event.source_type, entity_id, activity, time),
        )
