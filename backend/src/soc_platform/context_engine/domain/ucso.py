"""The Unified Security Context Object itself
(docs/architecture/03-event-schemas.md §5) — what Layer 6 agents actually
reason over; they never see a bare `NormalizedEvent` again. Assembled by
`application/build_context.py::BuildContextUseCase`, this module only
defines the shape.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from soc_platform.context_engine.domain.models import (
    ActorContext,
    AssetContext,
    GeoContext,
    HistoricalContext,
    ThreatIntelContext,
)
from soc_platform.events.domain.normalized_event import NormalizedEvent


@dataclass(frozen=True, slots=True)
class EnrichmentCompleteness:
    """Which sub-lookups actually had enough data to run, not just whether
    they returned without raising — our Module M19 mocks never fail, so
    "completeness" here tracks data availability (an indicator to check, an
    actor with a location baseline, ...), the more meaningful signal until a
    real, fallible provider replaces a mock in v2. A partially-enriched UCSO
    stays visible to agents/validators as such, per M3 §5, rather than
    silently looking complete.
    """

    asset: bool
    actor: bool
    threat_intel: bool
    geo: bool
    historical: bool


@dataclass(frozen=True, slots=True)
class ContextMetadata:
    enrichment_completeness: EnrichmentCompleteness
    enriched_at: datetime


@dataclass(frozen=True, slots=True)
class UnifiedSecurityContext:
    """M3 §5's UCSO. `asset`/`actor`/`geo` are nullable — genuinely missing
    context is itself a signal ("unknown assets are inherently
    higher-attention"), never silently substituted with a default.
    `threat_intel`/`historical_context` are never null: an indicator absent
    from the feed or a quiet 24 hours are real, complete answers.
    """

    event: NormalizedEvent
    asset: AssetContext | None
    actor: ActorContext | None
    threat_intel: ThreatIntelContext
    geo: GeoContext | None
    preliminary_mitre_candidates: tuple[str, ...]
    historical_context: HistoricalContext
    context_metadata: ContextMetadata

    def to_dict(self) -> dict:
        """Matches docs/architecture/03-event-schemas.md §5's example JSON
        shape — this is what eventually lands in `incidents.ucso_snapshot`
        (M4 §3) once Module M24's agents exist to trigger that write.
        """
        return {
            "event": self.event.to_dict(),
            "asset": (
                None
                if self.asset is None
                else {
                    "asset_id": self.asset.asset_id,
                    "name": self.asset.name,
                    "criticality": self.asset.criticality.value,
                    "owner": self.asset.owner,
                    "environment": self.asset.environment.value,
                    "tags": list(self.asset.tags),
                }
            ),
            "actor": (
                None
                if self.actor is None
                else {
                    "user_id": self.actor.user_id,
                    "username": self.actor.username,
                    "department": self.actor.department,
                    "is_privileged": self.actor.is_privileged,
                    "normal_locations": list(self.actor.normal_locations),
                    "normal_login_hours": (
                        None
                        if self.actor.normal_login_hours is None
                        else {
                            "start_hour_utc": self.actor.normal_login_hours.start_hour_utc,
                            "end_hour_utc": self.actor.normal_login_hours.end_hour_utc,
                            "timezone": self.actor.normal_login_hours.timezone,
                        }
                    ),
                }
            ),
            "threat_intel": {
                "ip_reputation": self.threat_intel.ip_reputation.value,
                "known_malicious": self.threat_intel.known_malicious,
                "sources": list(self.threat_intel.sources),
                "last_seen": (
                    self.threat_intel.last_seen.isoformat()
                    if self.threat_intel.last_seen
                    else None
                ),
            },
            "geo": (
                None
                if self.geo is None
                else {
                    "country": self.geo.country,
                    "city": self.geo.city,
                    "lat": self.geo.lat,
                    "lon": self.geo.lon,
                    "distance_from_normal_km": self.geo.distance_from_normal_km,
                    "is_anomalous_location": self.geo.is_anomalous_location,
                }
            ),
            "preliminary_mitre_candidates": list(self.preliminary_mitre_candidates),
            "historical_context": {
                "related_incident_ids": list(self.historical_context.related_incident_ids),
                "similar_event_count_24h": self.historical_context.similar_event_count_24h,
                "related_alert_ids": list(self.historical_context.related_alert_ids),
            },
            "context_metadata": {
                "enrichment_completeness": {
                    "asset": self.context_metadata.enrichment_completeness.asset,
                    "actor": self.context_metadata.enrichment_completeness.actor,
                    "threat_intel": self.context_metadata.enrichment_completeness.threat_intel,
                    "geo": self.context_metadata.enrichment_completeness.geo,
                    "historical": self.context_metadata.enrichment_completeness.historical,
                },
                "enriched_at": self.context_metadata.enriched_at.isoformat(),
            },
        }
