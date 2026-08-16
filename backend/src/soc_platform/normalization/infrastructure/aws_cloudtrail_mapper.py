"""Maps `raw.aws_cloudtrail` payloads (generator/infrastructure/aws_cloudtrail.py's
shape) to NormalizedEvent. Severity below is assigned by **rule, from the raw
payload's own fields only** — never from `_synthetic_ground_truth`, which
this module has no access to reason over even if it wanted to (the field is
carried through on the output unread, per docs/architecture/03-event-schemas.md
§4's access rule). This is the concrete mechanism behind "never trust the LLM
alone" (CLAUDE.md) starting one layer earlier than the agents: rule-based
severity exists before any LLM ever sees the event.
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

_LOGGING_EVENTS = {"StopLogging", "DeleteTrail"}


class AwsCloudTrailMapper:
    def map(self, raw_event: RawEvent) -> NormalizedEvent:
        p = raw_event.raw_payload
        event_name = p["eventName"]
        identity = p["userIdentity"]
        time = parse_iso(p["eventTime"])
        actor = Actor(
            user_id=identity.get("principalId"),
            username=identity.get("userName"),
            account_id=identity.get("accountId"),
            source_ip=p.get("sourceIPAddress"),
        )

        if event_name == "ConsoleLogin":
            success = p.get("responseElements", {}).get("ConsoleLogin") == "Success"
            ocsf = AUTHENTICATION
            activity = "console_login" if success else "console_login_failed"
            status = EventStatus.SUCCESS if success else EventStatus.FAILURE
            severity = Severity.INFORMATIONAL if success else Severity.MEDIUM

        elif event_name in _LOGGING_EVENTS:
            ocsf = EVENT_LOG_ACTIVITY
            activity = camel_to_snake(event_name)
            status = EventStatus.SUCCESS
            # Rule: disabling audit logging is always high severity, full stop
            # — no ambiguity here regardless of who did it or why.
            severity = Severity.HIGH

        elif event_name == "AttachUserPolicy":
            ocsf = USER_ACCESS_MANAGEMENT
            activity = "attach_user_policy"
            status = EventStatus.SUCCESS
            policy_arn = p.get("requestParameters", {}).get("policyArn", "")
            # Rule: granting AdministratorAccess specifically is high severity;
            # narrower policy grants are still worth a look, just not as loud.
            severity = (
                Severity.HIGH if policy_arn.endswith("AdministratorAccess") else Severity.MEDIUM
            )

        elif event_name == "CreateAccessKey":
            ocsf = ACCOUNT_CHANGE
            activity = "create_access_key"
            status = EventStatus.SUCCESS
            target_user = p.get("requestParameters", {}).get("userName")
            # Rule: creating a credential for a DIFFERENT identity than the
            # caller is structurally more suspicious than creating one's own.
            severity = (
                Severity.HIGH if target_user and target_user != actor.username else Severity.MEDIUM
            )

        else:
            ocsf = API_ACTIVITY
            activity = camel_to_snake(event_name)
            status = EventStatus.SUCCESS
            severity = Severity.INFORMATIONAL

        entity_id = identity.get("arn") or actor.username or "unknown"
        observables = []
        if actor.source_ip:
            observables.append(Observable(type="ip", value=actor.source_ip))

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
            message=f"{event_name} by {actor.username or 'unknown'} from {actor.source_ip}",
            actor=actor,
            observables=tuple(observables),
            unmapped={
                k: v
                for k, v in p.items()
                if k
                not in {
                    "eventName",
                    "userIdentity",
                    "eventTime",
                    "sourceIPAddress",
                    "requestParameters",
                    "responseElements",
                }
            },
            ground_truth=raw_event.ground_truth,
            dedup_key=compute_dedup_key(raw_event.source_type, entity_id, activity, time),
        )
