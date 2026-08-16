"""Maps `raw.gcp_audit` payloads (the protoPayload-based Cloud Audit Log
shape) to NormalizedEvent.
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
from soc_platform.normalization.infrastructure._util import camel_to_snake, parse_iso
from soc_platform.normalization.infrastructure.ocsf_classes import (
    ACCOUNT_CHANGE,
    API_ACTIVITY,
    AUTHENTICATION,
    EVENT_LOG_ACTIVITY,
    USER_ACCESS_MANAGEMENT,
)

_GRPC_PERMISSION_DENIED = 7


def _method_to_activity(method_name: str) -> str:
    parts = method_name.split(".")
    last = parts[-1]
    if last[:1].isupper():
        return camel_to_snake(last)
    return "_".join(parts[-2:]) if len(parts) >= 2 else camel_to_snake(last)


class GcpAuditMapper:
    def map(self, raw_event: RawEvent) -> NormalizedEvent:
        p = raw_event.raw_payload
        proto = p["protoPayload"]
        time = parse_iso(p["timestamp"])
        actor = Actor(
            username=proto.get("authenticationInfo", {}).get("principalEmail"),
            source_ip=proto.get("requestMetadata", {}).get("callerIp"),
            account_id=p.get("resource", {}).get("labels", {}).get("project_id"),
        )
        method_name = proto.get("methodName", "")
        status_code = proto.get("status", {}).get("code", 0)
        activity = _method_to_activity(method_name)

        if method_name == "google.iam.credentials.v1.GenerateAccessToken":
            ocsf = AUTHENTICATION
            severity = Severity.INFORMATIONAL
        elif method_name == "google.logging.v2.ConfigServiceV2.DeleteSink":
            ocsf = EVENT_LOG_ACTIVITY
            severity = Severity.HIGH
        elif method_name == "SetIamPolicy":
            ocsf = USER_ACCESS_MANAGEMENT
            deltas = proto.get("serviceData", {}).get("policyDelta", {}).get("bindingDeltas", [])
            granted_owner = any(d.get("role") == "roles/owner" for d in deltas)
            severity = Severity.HIGH if granted_owner else Severity.MEDIUM
        elif method_name == "google.iam.admin.v1.CreateServiceAccountKey":
            ocsf = ACCOUNT_CHANGE
            severity = Severity.HIGH
        else:
            ocsf = API_ACTIVITY
            severity = (
                Severity.LOW if status_code == _GRPC_PERMISSION_DENIED else Severity.INFORMATIONAL
            )

        status = EventStatus.FAILURE if status_code != 0 else EventStatus.SUCCESS
        entity_id = actor.username or "unknown"
        observables = [Observable(type="ip", value=actor.source_ip)] if actor.source_ip else []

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
            message=f"{method_name} by {actor.username}",
            actor=actor,
            observables=tuple(observables),
            unmapped={
                k: v for k, v in p.items() if k not in {"protoPayload", "timestamp", "resource"}
            },
            ground_truth=raw_event.ground_truth,
            dedup_key=compute_dedup_key(raw_event.source_type, entity_id, activity, time),
        )
