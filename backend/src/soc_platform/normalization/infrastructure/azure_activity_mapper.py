"""Maps `raw.azure_activity` payloads to NormalizedEvent. Azure genuinely
emits two different schemas (generator/infrastructure/azure_activity.py's
module docstring explains why) — this mapper branches on which one it's
looking at rather than pretending they're the same shape.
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
from soc_platform.normalization.infrastructure.ocsf_classes import (
    ACCOUNT_CHANGE,
    API_ACTIVITY,
    AUTHENTICATION,
    EVENT_LOG_ACTIVITY,
    USER_ACCESS_MANAGEMENT,
)

_HIGH_PRIVILEGE_ROLES = {"Owner", "Contributor"}


def _operation_to_activity(operation_name: str) -> str:
    parts = [p for p in operation_name.replace(".", "/").split("/") if p]
    return "_".join(p.lower() for p in parts[-2:]) if parts else "unknown_operation"


class AzureActivityMapper:
    def map(self, raw_event: RawEvent) -> NormalizedEvent:
        p = raw_event.raw_payload
        if "userPrincipalName" in p:
            return self._map_signin(raw_event, p)
        return self._map_activity_log(raw_event, p)

    def _map_signin(self, raw_event: RawEvent, p: dict) -> NormalizedEvent:
        time = parse_iso(p["createdDateTime"])
        actor = Actor(
            user_id=p.get("userId"),
            username=p.get("userPrincipalName"),
            source_ip=p.get("ipAddress"),
        )
        success = p.get("status", {}).get("errorCode") == 0
        status = EventStatus.SUCCESS if success else EventStatus.FAILURE

        if not success:
            severity = Severity.MEDIUM
        elif p.get("riskState") == "atRisk":
            # Rule: Azure AD's own risk engine flagged this sign-in — a
            # legitimate signal to escalate severity on, distinct from our
            # ground truth.
            severity = Severity.HIGH
        else:
            severity = Severity.INFORMATIONAL

        entity_id = actor.username or "unknown"
        observables = [Observable(type="ip", value=actor.source_ip)] if actor.source_ip else []

        return NormalizedEvent(
            raw_event_id=raw_event.event_id,
            category=AUTHENTICATION.category,
            category_uid=AUTHENTICATION.category_uid,
            class_name=AUTHENTICATION.class_name,
            class_uid=AUTHENTICATION.class_uid,
            activity_name="sign_in",
            time=time,
            ingested_at=raw_event.ingestion_ts,
            severity=severity,
            status=status,
            message=f"Sign-in for {actor.username} from {actor.source_ip}",
            actor=actor,
            observables=tuple(observables),
            unmapped={
                k: v
                for k, v in p.items()
                if k
                not in {"userPrincipalName", "userId", "ipAddress", "createdDateTime", "status"}
            },
            ground_truth=raw_event.ground_truth,
            dedup_key=compute_dedup_key(raw_event.source_type, entity_id, "sign_in", time),
        )

    def _map_activity_log(self, raw_event: RawEvent, p: dict) -> NormalizedEvent:
        time = parse_iso(p["eventTimestamp"])
        actor = Actor(username=p.get("caller"), source_ip=p.get("callerIpAddress"))
        operation_name = p.get("operationName", {}).get("value", "")
        activity = _operation_to_activity(operation_name)
        properties = p.get("properties", {})

        if operation_name == "Microsoft.Insights/diagnosticSettings/delete":
            ocsf = EVENT_LOG_ACTIVITY
            severity = Severity.HIGH
        elif operation_name == "Microsoft.Authorization/roleAssignments/write":
            ocsf = USER_ACCESS_MANAGEMENT
            role = properties.get("roleDefinitionName", "")
            severity = Severity.HIGH if role in _HIGH_PRIVILEGE_ROLES else Severity.MEDIUM
        elif operation_name == "Microsoft.Graph/applications/credentials/write":
            ocsf = ACCOUNT_CHANGE
            severity = Severity.HIGH
        else:
            ocsf = API_ACTIVITY
            severity = Severity.INFORMATIONAL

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
            status=EventStatus.SUCCESS,
            message=f"{operation_name} by {actor.username}",
            actor=actor,
            observables=tuple(observables),
            unmapped={
                k: v
                for k, v in p.items()
                if k
                not in {
                    "operationName",
                    "caller",
                    "callerIpAddress",
                    "eventTimestamp",
                    "properties",
                }
            },
            ground_truth=raw_event.ground_truth,
            dedup_key=compute_dedup_key(raw_event.source_type, entity_id, activity, time),
        )
