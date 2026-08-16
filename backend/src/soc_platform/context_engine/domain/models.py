"""UCSO sub-objects (docs/architecture/03-event-schemas.md §5): `AssetContext`
and `ActorContext` (Module M18); `ThreatIntelContext`, `GeoContext`, and
`MitreTechniqueReference` (Module M19); `HistoricalContext` (Module M20) —
everything the Context Engine (Layer 4) attaches to a normalized event before
any agent reasons over it (docs/architecture/01-system-architecture.md §3's
"enrichment happens before the agents run" decision). The UCSO assembly
itself (`UnifiedSecurityContext`, `BuildContextUseCase`) lives in
`domain/ucso.py` / `application/build_context.py` — also Module M20.

Framework-free per docs/architecture/02-folder-structure.md §3 — plain
dataclasses, no SQLAlchemy here (that's `infrastructure/models.py`'s job).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from soc_platform.shared_kernel.domain.value_objects import DomainValueError


class AssetCriticality(StrEnum):
    """docs/architecture/04-postgres-schema.md §3's `assets.criticality`
    values, typed here rather than left as a bare string so an invalid tier
    fails at construction, not at some later dashboard render.
    """

    TIER0 = "tier0"  # crown jewels: prod databases, prod cloud control plane
    TIER1 = "tier1"  # production infrastructure
    TIER2 = "tier2"  # privileged-user endpoints, non-prod infrastructure
    TIER3 = "tier3"  # everything else


class Environment(StrEnum):
    PRODUCTION = "production"
    STAGING = "staging"
    DEVELOPMENT = "development"


@dataclass(frozen=True, slots=True)
class AssetContext:
    """Matches docs/architecture/03-event-schemas.md §5's `asset` UCSO field
    exactly: `{ asset_id, name, criticality, owner, environment, tags[] }`.
    """

    asset_id: str
    name: str
    criticality: AssetCriticality
    owner: str
    environment: Environment
    tags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.asset_id.strip():
            raise DomainValueError("AssetContext requires a non-empty asset_id")
        if not self.name.strip():
            raise DomainValueError("AssetContext requires a non-empty name")


@dataclass(frozen=True, slots=True)
class NormalLoginHours:
    """`users.normal_login_hours` (M4 §3) — the baseline an actual login
    event's `time` gets compared against later (Layer 6's anomaly signal:
    "why is this happening at 3am").
    """

    start_hour_utc: int
    end_hour_utc: int
    timezone: str = "UTC"

    def __post_init__(self) -> None:
        if not (0 <= self.start_hour_utc <= 23) or not (0 <= self.end_hour_utc <= 23):
            raise DomainValueError("NormalLoginHours hours must be in [0, 23]")


@dataclass(frozen=True, slots=True)
class ActorContext:
    """Matches docs/architecture/03-event-schemas.md §5's `actor` UCSO field:
    `{ user_id, username, department, is_privileged, normal_locations[],
    normal_login_hours }` — the IAM/user baseline a `NormalizedEvent.actor`
    is compared against.
    """

    user_id: str
    username: str
    department: str
    is_privileged: bool
    normal_locations: tuple[str, ...] = field(default_factory=tuple)
    normal_login_hours: NormalLoginHours | None = None

    def __post_init__(self) -> None:
        if not self.user_id.strip():
            raise DomainValueError("ActorContext requires a non-empty user_id")
        if not self.username.strip():
            raise DomainValueError("ActorContext requires a non-empty username")


class IpReputation(StrEnum):
    """M3 §5's `threat_intel.ip_reputation` values. `SUSPICIOUS` is modeled
    but Module M19's mock feed never actually returns it — the fixture data
    it's built from (`generator/infrastructure/fixtures.py`) only has
    clean-vs-malicious indicators, no real "gray zone" list to back a
    suspicious verdict with; inventing one would be a guess dressed up as
    data. Kept in the enum since a real feed (v2) legitimately has this tier.
    """

    CLEAN = "clean"
    SUSPICIOUS = "suspicious"
    MALICIOUS = "malicious"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class ThreatIntelContext:
    """Matches docs/architecture/03-event-schemas.md §5's `threat_intel` UCSO
    field: `{ ip_reputation, known_malicious, sources[], last_seen }`. Not
    IP-only despite the field name — Module M19's `ThreatIntelService` looks
    up any indicator (IP or domain), since firewall/DNS mappers (M16)
    explicitly deferred "is this a known-bad IP/domain" to this layer rather
    than hardcoding either list into a mapper.
    """

    ip_reputation: IpReputation
    known_malicious: bool
    sources: tuple[str, ...] = ()
    last_seen: datetime | None = None


@dataclass(frozen=True, slots=True)
class GeoContext:
    """Matches docs/architecture/03-event-schemas.md §5's `geo` UCSO field:
    `{ country, city, lat, lon, distance_from_normal_km,
    is_anomalous_location }`. `None` fields mean the IP didn't resolve
    against Module M19's mock GeoIP data — an unresolved lookup, not an
    error (same "missing is a signal, not a crash" pattern as
    `AssetRepository.get`).
    """

    country: str | None
    city: str | None
    lat: float | None
    lon: float | None
    distance_from_normal_km: float | None
    is_anomalous_location: bool


@dataclass(frozen=True, slots=True)
class MitreTechniqueReference:
    """One row of the `mitre_techniques` canonical reference table (M4 §3) —
    real ATT&CK data (name/tactics/description), not invented, sourced the
    same way M16 sourced OCSF class UIDs: fetched from the authoritative
    source (attack.mitre.org) rather than typed from memory. See
    `infrastructure/mitre_techniques_reference.py` for which fetches
    succeeded live vs. fell back to well-established framework knowledge
    after a transient fetch failure — documented there, not glossed over.
    """

    technique_id: str
    name: str
    tactics: tuple[str, ...]
    description: str

    def __post_init__(self) -> None:
        if not self.technique_id.strip():
            raise DomainValueError("MitreTechniqueReference requires a non-empty technique_id")


@dataclass(frozen=True, slots=True)
class HistoricalContext:
    """Matches docs/architecture/03-event-schemas.md §5's `historical_context`
    UCSO field: `{ related_incident_ids[], similar_event_count_24h,
    related_alert_ids[] }`.

    As of Module M20, `related_incident_ids`/`related_alert_ids` are always
    empty — not a stub, an accurate reflection of the pipeline's current
    state: the `incidents` table (M4 §3) has no rows until Module M24's
    agents create the first one. `similar_event_count_24h` needs no incident
    history at all — it's computed directly from `normalized_events` (M17),
    which is real, populated data right now.
    """

    similar_event_count_24h: int
    related_incident_ids: tuple[str, ...] = ()
    related_alert_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.similar_event_count_24h < 0:
            raise DomainValueError("similar_event_count_24h cannot be negative")
