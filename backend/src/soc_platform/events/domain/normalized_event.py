"""NormalizedEvent — the OCSF-aligned schema from
docs/architecture/03-event-schemas.md §3. This is what Normalization (Layer 3,
Module M16/M17) produces from a RawEvent, and what Context Engine (Layer 4)
and every agent downstream actually reasons over — nothing downstream ever
sees a bare RawEvent again.

`category`/`class_name` are stored as human-readable OCSF names (matching M3
§3's field design); the numeric `category_uid`/`class_uid` pair each mapper
assigns is looked up from the real OCSF schema (schema.ocsf.io) at mapping
time — see normalization/infrastructure/ocsf_classes.py — not invented here.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from soc_platform.events.domain.ground_truth import GroundTruth
from soc_platform.shared_kernel.domain.value_objects import DomainValueError


class Severity(StrEnum):
    INFORMATIONAL = "informational"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class EventStatus(StrEnum):
    SUCCESS = "success"
    FAILURE = "failure"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class Actor:
    user_id: str | None = None
    username: str | None = None
    account_id: str | None = None
    source_ip: str | None = None


@dataclass(frozen=True, slots=True)
class Device:
    hostname: str | None = None
    ip: str | None = None
    os: str | None = None


@dataclass(frozen=True, slots=True)
class NetworkEndpoint:
    ip: str | None = None
    port: int | None = None
    domain: str | None = None


@dataclass(frozen=True, slots=True)
class Observable:
    type: str
    value: str


@dataclass(frozen=True, slots=True)
class NormalizedEvent:
    raw_event_id: uuid.UUID
    category: str
    category_uid: int
    class_name: str
    class_uid: int
    activity_name: str
    time: datetime
    ingested_at: datetime
    severity: Severity
    status: EventStatus
    message: str
    actor: Actor = field(default_factory=Actor)
    device: Device | None = None
    src_endpoint: NetworkEndpoint | None = None
    dst_endpoint: NetworkEndpoint | None = None
    observables: tuple[Observable, ...] = ()
    unmapped: dict = field(default_factory=dict)
    ground_truth: GroundTruth | None = None
    dedup_key: str | None = None  # set by normalization/domain/dedup.py, not here
    normalized_event_id: uuid.UUID = field(default_factory=uuid.uuid4)

    def __post_init__(self) -> None:
        if not self.category.strip() or not self.class_name.strip():
            raise DomainValueError("NormalizedEvent requires non-empty category and class_name")
        if not self.activity_name.strip():
            raise DomainValueError("NormalizedEvent requires a non-empty activity_name")

    def to_dict(self) -> dict:
        """Field names match docs/architecture/03-event-schemas.md §3 exactly
        — this is the shape Module M4's `normalized_events` table and every
        downstream consumer expect.
        """
        return {
            "normalized_event_id": str(self.normalized_event_id),
            "raw_event_id": str(self.raw_event_id),
            "dedup_key": self.dedup_key,
            "category": self.category,
            "category_uid": self.category_uid,
            "class_name": self.class_name,
            "class_uid": self.class_uid,
            "activity_name": self.activity_name,
            "time": self.time.isoformat(),
            "ingested_at": self.ingested_at.isoformat(),
            "severity": self.severity.value,
            "status": self.status.value,
            "actor": {
                "user_id": self.actor.user_id,
                "username": self.actor.username,
                "account_id": self.actor.account_id,
                "source_ip": self.actor.source_ip,
            },
            "device": (
                None
                if self.device is None
                else {"hostname": self.device.hostname, "ip": self.device.ip, "os": self.device.os}
            ),
            "src_endpoint": (
                None
                if self.src_endpoint is None
                else {
                    "ip": self.src_endpoint.ip,
                    "port": self.src_endpoint.port,
                    "domain": self.src_endpoint.domain,
                }
            ),
            "dst_endpoint": (
                None
                if self.dst_endpoint is None
                else {
                    "ip": self.dst_endpoint.ip,
                    "port": self.dst_endpoint.port,
                    "domain": self.dst_endpoint.domain,
                }
            ),
            "message": self.message,
            "observables": [{"type": o.type, "value": o.value} for o in self.observables],
            "unmapped": self.unmapped,
            "raw_event_ref": str(self.raw_event_id),
            "_synthetic_ground_truth": (
                self.ground_truth.to_payload() if self.ground_truth is not None else None
            ),
        }
