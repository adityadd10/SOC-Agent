"""Maps `raw.windows_event` payloads to NormalizedEvent, keyed off EventID
exactly as docs/architecture/03-event-schemas.md §3 specifies.

For logon events (4624/4625) the person of interest is `TargetUserName` (who's
logging in), not `SubjectUserName` (often the machine account performing the
audit) — for every other event type here, `SubjectUserName` is the actual
actor. Getting this backwards would mean every mapped logon event's `actor`
is a machine account instead of the person who logged in, silently breaking
every downstream correlation keyed on username.
"""

from __future__ import annotations

from soc_platform.events.domain.normalized_event import (
    Actor,
    Device,
    EventStatus,
    NormalizedEvent,
    Severity,
)
from soc_platform.events.domain.raw_event import RawEvent
from soc_platform.normalization.domain.dedup import compute_dedup_key
from soc_platform.normalization.domain.validation import UNMAPPED_CATEGORY, UNMAPPED_CLASS_NAME
from soc_platform.normalization.infrastructure._util import parse_iso
from soc_platform.normalization.infrastructure.ocsf_classes import (
    ACCOUNT_CHANGE,
    AUTHENTICATION,
    EVENT_LOG_ACTIVITY,
    GROUP_MANAGEMENT,
    PROCESS_ACTIVITY,
    USER_ACCESS_MANAGEMENT,
)

_SUSPICIOUS_COMMANDLINE_MARKERS = ("-enc", "-encodedcommand", "urlcache", "javascript:")


class WindowsEventMapper:
    def map(self, raw_event: RawEvent) -> NormalizedEvent:
        p = raw_event.raw_payload
        event_id = p["EventID"]
        data = p["EventData"]
        time = parse_iso(p["TimeCreated"])
        device = Device(hostname=p.get("Computer"))

        handler = getattr(self, f"_event_{event_id}", None)
        if handler is None:
            return self._unmapped(raw_event, p, data, time, device)
        return handler(raw_event, p, data, time, device)

    def _event_4624(self, raw_event, p, data, time, device):
        return self._logon(raw_event, p, data, time, device, success=True)

    def _event_4625(self, raw_event, p, data, time, device):
        return self._logon(raw_event, p, data, time, device, success=False)

    def _logon(self, raw_event, p, data, time, device, *, success: bool):
        actor = Actor(user_id=data.get("TargetUserSid"), username=data.get("TargetUserName"))
        entity_id = f"{device.hostname}:{actor.username}"
        activity = "logon" if success else "logon_failed"
        return self._build(
            raw_event,
            p,
            time,
            device,
            actor,
            AUTHENTICATION,
            activity,
            status=EventStatus.SUCCESS if success else EventStatus.FAILURE,
            severity=Severity.INFORMATIONAL if success else Severity.MEDIUM,
            message=f"{activity} for {actor.username} on {device.hostname}",
            entity_id=entity_id,
        )

    def _event_4688(self, raw_event, p, data, time, device):
        actor = Actor(username=data.get("SubjectUserName"))
        command_line = (data.get("CommandLine") or "").lower()
        # Rule: a small set of command-line markers commonly seen in
        # encoded/LOLBin execution — deterministic, not an LLM guess.
        suspicious = any(marker in command_line for marker in _SUSPICIOUS_COMMANDLINE_MARKERS)
        return self._build(
            raw_event,
            p,
            time,
            device,
            actor,
            PROCESS_ACTIVITY,
            "process_create",
            status=EventStatus.SUCCESS,
            severity=Severity.HIGH if suspicious else Severity.INFORMATIONAL,
            message=f"Process created: {data.get('NewProcessName')} by {actor.username}",
            entity_id=f"{device.hostname}:{actor.username}",
        )

    def _event_4672(self, raw_event, p, data, time, device):
        actor = Actor(user_id=data.get("SubjectUserSid"), username=data.get("SubjectUserName"))
        return self._build(
            raw_event,
            p,
            time,
            device,
            actor,
            USER_ACCESS_MANAGEMENT,
            "privilege_use",
            status=EventStatus.SUCCESS,
            severity=Severity.INFORMATIONAL,
            message=f"Special privileges assigned to {actor.username}",
            entity_id=f"{device.hostname}:{actor.username}",
        )

    def _event_1102(self, raw_event, p, data, time, device):
        actor = Actor(user_id=data.get("SubjectUserSid"), username=data.get("SubjectUserName"))
        return self._build(
            raw_event,
            p,
            time,
            device,
            actor,
            EVENT_LOG_ACTIVITY,
            "audit_log_cleared",
            status=EventStatus.SUCCESS,
            # Rule: clearing the Security event log is always high severity —
            # there is no benign reason for this to happen routinely.
            severity=Severity.HIGH,
            message=f"Security audit log cleared by {actor.username} on {device.hostname}",
            entity_id=f"{device.hostname}:{actor.username}",
        )

    def _event_4720(self, raw_event, p, data, time, device):
        actor = Actor(username=data.get("SubjectUserName"))
        return self._build(
            raw_event,
            p,
            time,
            device,
            actor,
            ACCOUNT_CHANGE,
            "user_created",
            status=EventStatus.SUCCESS,
            severity=Severity.MEDIUM,
            message=f"User {data.get('TargetUserName')} created by {actor.username}",
            entity_id=f"{device.hostname}:{data.get('TargetUserName')}",
        )

    def _event_4732(self, raw_event, p, data, time, device):
        actor = Actor(username=data.get("SubjectUserName"))
        target_group = data.get("TargetUserName", "")
        return self._build(
            raw_event,
            p,
            time,
            device,
            actor,
            GROUP_MANAGEMENT,
            "added_to_group",
            status=EventStatus.SUCCESS,
            # Rule: additions to Administrators specifically outrank other groups.
            severity=Severity.HIGH if target_group == "Administrators" else Severity.MEDIUM,
            message=f"{data.get('MemberName')} added to {target_group} by {actor.username}",
            entity_id=f"{device.hostname}:{data.get('MemberName')}",
        )

    def _unmapped(self, raw_event, p, data, time, device):
        actor = Actor(username=data.get("SubjectUserName") or data.get("TargetUserName"))
        return NormalizedEvent(
            raw_event_id=raw_event.event_id,
            category=UNMAPPED_CATEGORY,
            category_uid=0,
            class_name=UNMAPPED_CLASS_NAME,
            class_uid=0,
            activity_name=f"windows_event_{p['EventID']}",
            time=time,
            ingested_at=raw_event.ingestion_ts,
            severity=Severity.INFORMATIONAL,
            status=EventStatus.UNKNOWN,
            message=f"Unmapped Windows EventID {p['EventID']}",
            actor=actor,
            device=device,
            unmapped=p,
            ground_truth=raw_event.ground_truth,
            dedup_key=compute_dedup_key(
                raw_event.source_type, f"{device.hostname}:{p['EventID']}", "unmapped", time
            ),
        )

    def _build(
        self,
        raw_event,
        p,
        time,
        device,
        actor,
        ocsf,
        activity,
        *,
        status,
        severity,
        message,
        entity_id,
    ):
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
            message=message,
            actor=actor,
            device=device,
            unmapped={
                k: v for k, v in p.items() if k not in {"EventID", "TimeCreated", "EventData"}
            },
            ground_truth=raw_event.ground_truth,
            dedup_key=compute_dedup_key(raw_event.source_type, entity_id, activity, time),
        )
