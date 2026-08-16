"""Maps `raw.linux_syslog` payloads to NormalizedEvent. Unlike the structured
sources, the identity here lives inside a free-text `message` field — real
syslog normalization always involves this kind of regex extraction; it's not
a shortcut specific to this mapper.
"""

from __future__ import annotations

import re

from soc_platform.events.domain.normalized_event import (
    Actor,
    Device,
    EventStatus,
    NormalizedEvent,
    Severity,
)
from soc_platform.events.domain.raw_event import RawEvent
from soc_platform.normalization.domain.dedup import compute_dedup_key
from soc_platform.normalization.infrastructure._util import parse_iso
from soc_platform.normalization.infrastructure.ocsf_classes import (
    ACCOUNT_CHANGE,
    AUTHENTICATION,
    EVENT_LOG_ACTIVITY,
    PROCESS_ACTIVITY,
    SCHEDULED_JOB_ACTIVITY,
    USER_ACCESS_MANAGEMENT,
)

_SSHD_USER = re.compile(r"for (\S+) from")
_SUDO_USER = re.compile(r"^(\S+) :")
_USERADD_USER = re.compile(r"name=(\S+?),")
_SUSPICIOUS_MARKERS = ("| bash", "nc -e", "base64 -d")


def _extract_username(process: str, message: str) -> str | None:
    if process == "sshd":
        m = _SSHD_USER.search(message)
    elif process == "sudo":
        m = _SUDO_USER.search(message)
    elif process == "useradd":
        m = _USERADD_USER.search(message)
    else:
        m = None
    return m.group(1) if m else None


class LinuxSyslogMapper:
    def map(self, raw_event: RawEvent) -> NormalizedEvent:
        p = raw_event.raw_payload
        process = p["process"]
        message = p["message"]
        time = parse_iso(p["timestamp"])
        device = Device(hostname=p.get("host"))
        actor = Actor(username=_extract_username(process, message))
        entity_id = f"{device.hostname}:{process}"

        if process == "sshd" and "Accepted" in message:
            ocsf, activity, status, severity = (
                AUTHENTICATION,
                "ssh_logon",
                EventStatus.SUCCESS,
                Severity.INFORMATIONAL,
            )
        elif process == "sshd" and "Failed password" in message:
            ocsf, activity, status, severity = (
                AUTHENTICATION,
                "ssh_logon_failed",
                EventStatus.FAILURE,
                Severity.MEDIUM,
            )
        elif process == "sudo" and "systemctl stop rsyslog" in message:
            ocsf, activity, status, severity = (
                EVENT_LOG_ACTIVITY,
                "logging_disabled",
                EventStatus.SUCCESS,
                Severity.HIGH,
            )
        elif process == "sudo" and "usermod -aG sudo" in message:
            ocsf, activity, status, severity = (
                USER_ACCESS_MANAGEMENT,
                "group_membership_change",
                EventStatus.SUCCESS,
                Severity.HIGH,
            )
        elif process == "sudo":
            ocsf, activity, status, severity = (
                PROCESS_ACTIVITY,
                "sudo_exec",
                EventStatus.SUCCESS,
                Severity.INFORMATIONAL,
            )
        elif process == "CRON":
            ocsf, activity, status, severity = (
                SCHEDULED_JOB_ACTIVITY,
                "scheduled_job_exec",
                EventStatus.SUCCESS,
                Severity.INFORMATIONAL,
            )
        elif process == "useradd":
            ocsf, activity, status, severity = (
                ACCOUNT_CHANGE,
                "user_created",
                EventStatus.SUCCESS,
                Severity.MEDIUM,
            )
        else:
            # bash/nc/base64/other process-launch lines — rule-based on
            # message content, not on process name alone (plenty of
            # legitimate `bash -c '...'` lines exist too).
            suspicious = any(marker in message for marker in _SUSPICIOUS_MARKERS)
            ocsf = PROCESS_ACTIVITY
            activity = "process_create"
            status = EventStatus.SUCCESS
            severity = Severity.HIGH if suspicious else Severity.INFORMATIONAL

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
            unmapped={k: v for k, v in p.items() if k not in {"timestamp", "host", "message"}},
            ground_truth=raw_event.ground_truth,
            dedup_key=compute_dedup_key(raw_event.source_type, entity_id, activity, time),
        )
