"""Maps `raw.dns` payloads to NormalizedEvent. Same principle as the firewall
mapper: no hardcoded "known-bad domain" list here — that's Layer 4's job.
Severity here comes only from structural signals available at normalization
time (did it resolve, is it an unusual query type).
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
from soc_platform.normalization.infrastructure.ocsf_classes import DNS_ACTIVITY

# TXT queries are legitimate (SPF/DKIM lookups, etc.) but unusual enough in
# ordinary client traffic, and common enough in DNS-tunneling-style
# exfiltration, to warrant a mild structural bump — not a verdict.
_UNUSUAL_QUERY_TYPES = {"TXT"}


class DnsMapper:
    def map(self, raw_event: RawEvent) -> NormalizedEvent:
        p = raw_event.raw_payload
        time = parse_iso(p["timestamp"])
        resolved = p.get("response_code") == "NOERROR"
        query_type = p.get("query_type", "A")

        if not resolved:
            severity = Severity.LOW
        elif query_type in _UNUSUAL_QUERY_TYPES:
            severity = Severity.MEDIUM
        else:
            severity = Severity.INFORMATIONAL

        actor = Actor(source_ip=p.get("client_ip"))
        entity_id = f"{p.get('client_ip')}:{p.get('query_name')}"
        observables = [
            Observable(type="ip", value=p.get("client_ip")),
            Observable(type="domain", value=p.get("query_name")),
        ]
        for answer in p.get("answers", []):
            if answer.count(".") == 3:  # crude but adequate IPv4-shaped check
                observables.append(Observable(type="ip", value=answer))

        return NormalizedEvent(
            raw_event_id=raw_event.event_id,
            category=DNS_ACTIVITY.category,
            category_uid=DNS_ACTIVITY.category_uid,
            class_name=DNS_ACTIVITY.class_name,
            class_uid=DNS_ACTIVITY.class_uid,
            activity_name="dns_query",
            time=time,
            ingested_at=raw_event.ingestion_ts,
            severity=severity,
            status=EventStatus.SUCCESS if resolved else EventStatus.FAILURE,
            message=f"DNS {query_type} query for {p.get('query_name')} from {p.get('client_ip')}",
            actor=actor,
            observables=tuple(observables),
            unmapped={
                k: v
                for k, v in p.items()
                if k not in {"timestamp", "client_ip", "query_name", "query_type", "response_code"}
            },
            ground_truth=raw_event.ground_truth,
            dedup_key=compute_dedup_key(raw_event.source_type, entity_id, "dns_query", time),
        )
