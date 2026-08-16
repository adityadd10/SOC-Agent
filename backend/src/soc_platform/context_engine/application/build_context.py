"""`BuildContextUseCase` — the Context Engine's actual job (Layer 4,
docs/architecture/01-system-architecture.md §3): given a `NormalizedEvent`,
assemble the full UCSO by calling every port Modules M18-M20 defined.
Depends only on ports (`context_engine/domain/ports.py`), never a concrete
infrastructure class — the composition root
(`interfaces/workers/demo_build_context_main.py`) wires the real Postgres
repositories and mock TI/GeoIP services; tests wire fakes.
"""

from __future__ import annotations

from datetime import UTC, datetime

from soc_platform.context_engine.domain.mitre_candidate_rules import candidates_for
from soc_platform.context_engine.domain.models import (
    ActorContext,
    AssetContext,
    IpReputation,
    ThreatIntelContext,
)
from soc_platform.context_engine.domain.ports import (
    AssetRepository,
    GeoIpService,
    HistoricalContextRepository,
    ThreatIntelService,
    UserRepository,
)
from soc_platform.context_engine.domain.ucso import (
    ContextMetadata,
    EnrichmentCompleteness,
    UnifiedSecurityContext,
)
from soc_platform.events.domain.normalized_event import NormalizedEvent

# Returned directly, without calling ThreatIntelService, when an event has no
# IP/domain to check at all — a real "nothing to look up" answer, not a
# probe against the feed with a nonsense empty-string indicator.
_NO_INDICATOR_THREAT_INTEL = ThreatIntelContext(
    ip_reputation=IpReputation.UNKNOWN, known_malicious=False
)


class BuildContextUseCase:
    def __init__(
        self,
        asset_repository: AssetRepository,
        user_repository: UserRepository,
        threat_intel_service: ThreatIntelService,
        geo_ip_service: GeoIpService,
        historical_context_repository: HistoricalContextRepository,
    ) -> None:
        self._assets = asset_repository
        self._users = user_repository
        self._threat_intel = threat_intel_service
        self._geo = geo_ip_service
        self._historical = historical_context_repository

    async def build(self, event: NormalizedEvent) -> UnifiedSecurityContext:
        asset = await self._resolve_asset(event)
        actor = await self._resolve_actor(event)

        indicator = self._primary_indicator(event)
        threat_intel = (
            await self._threat_intel.lookup(indicator)
            if indicator is not None
            else _NO_INDICATOR_THREAT_INTEL
        )

        geo = None
        if event.actor.source_ip is not None:
            home_regions = actor.normal_locations if actor is not None else ()
            geo = await self._geo.resolve(event.actor.source_ip, home_regions)

        historical = await self._historical.build(event)

        completeness = EnrichmentCompleteness(
            asset=asset is not None,
            actor=actor is not None,
            threat_intel=indicator is not None,
            geo=geo is not None,
            historical=True,  # the query always runs; a quiet 24h is a real answer
        )

        return UnifiedSecurityContext(
            event=event,
            asset=asset,
            actor=actor,
            threat_intel=threat_intel,
            geo=geo,
            preliminary_mitre_candidates=candidates_for(
                event.category, event.class_name, event.activity_name, event.severity
            ),
            historical_context=historical,
            context_metadata=ContextMetadata(
                enrichment_completeness=completeness,
                enriched_at=datetime.now(UTC),
            ),
        )

    async def _resolve_asset(self, event: NormalizedEvent) -> AssetContext | None:
        asset_id = None
        if event.device is not None and event.device.hostname is not None:
            asset_id = event.device.hostname
        elif event.actor.account_id is not None:
            asset_id = event.actor.account_id

        if asset_id is None:
            return None
        return await self._assets.get(asset_id)

    async def _resolve_actor(self, event: NormalizedEvent) -> ActorContext | None:
        if event.actor.user_id is not None:
            found = await self._users.get(event.actor.user_id)
            if found is not None:
                return found
        # Fallback, not a first choice: some sources' native user_id format
        # (a Windows SID, an AWS principal ID) doesn't match the directory's
        # id space at all — username is the one field every source's mapper
        # reliably sets to the same value the directory uses
        # (context_engine/README.md's "two identity spaces" note, M18).
        if event.actor.username is not None:
            return await self._users.get_by_username(event.actor.username)
        return None

    @staticmethod
    def _primary_indicator(event: NormalizedEvent) -> str | None:
        """What Threat Intel actually checks: the acting IP if the mapper
        set one, else the first ip/domain observable a mapper attached —
        never both, since one meaningful check beats several redundant ones
        for the same event.
        """
        if event.actor.source_ip is not None:
            return event.actor.source_ip
        for observable in event.observables:
            if observable.type in {"ip", "domain"}:
                return observable.value
        return None
