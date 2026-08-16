"""A hand-built `UnifiedSecurityContext`, constructed directly (not via
`BuildContextUseCase`) since node tests need a fully-formed UCSO as *input*,
the same role `tests/context_engine/test_build_context.py`'s `_event()`
helper plays for that module's tests.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from soc_platform.context_engine.domain.models import (
    ActorContext,
    AssetContext,
    AssetCriticality,
    Environment,
    GeoContext,
    HistoricalContext,
    IpReputation,
    ThreatIntelContext,
)
from soc_platform.context_engine.domain.ucso import (
    ContextMetadata,
    EnrichmentCompleteness,
    UnifiedSecurityContext,
)
from soc_platform.events.domain.normalized_event import (
    Actor,
    EventStatus,
    NormalizedEvent,
    Severity,
)

_ASSET = AssetContext(
    asset_id="prod-db-01.corp.local",
    name="Prod DB 01",
    criticality=AssetCriticality.TIER0,
    owner="platform-engineering",
    environment=Environment.PRODUCTION,
)
_ACTOR = ActorContext(
    user_id="AIDA1J2ALVAREZ",
    username="j.alvarez",
    department="Finance",
    is_privileged=False,
    normal_locations=("us-east-1",),
)


def _event(**overrides) -> NormalizedEvent:
    defaults = dict(
        raw_event_id=uuid.uuid4(),
        category="Identity & Access Management",
        category_uid=3,
        class_name="Authentication",
        class_uid=3002,
        activity_name="console_login",
        time=datetime.now(UTC),
        ingested_at=datetime.now(UTC),
        severity=Severity.MEDIUM,
        status=EventStatus.SUCCESS,
        message="test event",
        actor=Actor(user_id="AIDA1J2ALVAREZ", username="j.alvarez"),
    )
    defaults.update(overrides)
    return NormalizedEvent(**defaults)


def make_ucso(
    *,
    asset: AssetContext | None = _ASSET,
    actor: ActorContext | None = _ACTOR,
    known_malicious: bool = False,
    is_anomalous_location: bool = False,
    preliminary_mitre_candidates: tuple[str, ...] = ("T1078",),
    similar_event_count_24h: int = 0,
    severity: Severity = Severity.MEDIUM,
    event: NormalizedEvent | None = None,
) -> UnifiedSecurityContext:
    return UnifiedSecurityContext(
        event=event or _event(severity=severity),
        asset=asset,
        actor=actor,
        threat_intel=ThreatIntelContext(
            ip_reputation=IpReputation.MALICIOUS if known_malicious else IpReputation.UNKNOWN,
            known_malicious=known_malicious,
        ),
        geo=GeoContext(
            country="RO" if is_anomalous_location else "US",
            city=None,
            lat=None,
            lon=None,
            distance_from_normal_km=9000.0 if is_anomalous_location else 0.0,
            is_anomalous_location=is_anomalous_location,
        ),
        preliminary_mitre_candidates=preliminary_mitre_candidates,
        historical_context=HistoricalContext(similar_event_count_24h=similar_event_count_24h),
        context_metadata=ContextMetadata(
            enrichment_completeness=EnrichmentCompleteness(
                asset=asset is not None,
                actor=actor is not None,
                threat_intel=True,
                geo=True,
                historical=True,
            ),
            enriched_at=datetime.now(UTC),
        ),
    )
