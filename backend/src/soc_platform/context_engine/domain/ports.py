"""Read-side ports the Context Engine's future `BuildContextUseCase` (Module
M20) will depend on — defined now, alongside the data they read, so M20
composes against a stable interface rather than reaching into
`infrastructure/` directly (docs/architecture/02-folder-structure.md §3's
dependency-direction rule).

Lookup is by the same keys `NormalizedEvent.actor`/`.device` already carry
(`events/domain/normalized_event.py`) — `asset_id` is whatever a mapper set
as `device.hostname` or `actor.account_id`; `user_id`/`username` mirror
`actor.user_id`/`actor.username` — so M20 never has to invent a translation
layer between the two.
"""

from __future__ import annotations

from typing import Protocol

from soc_platform.context_engine.domain.models import (
    ActorContext,
    AssetContext,
    GeoContext,
    HistoricalContext,
    MitreTechniqueReference,
    ThreatIntelContext,
)
from soc_platform.events.domain.normalized_event import NormalizedEvent


class AssetRepository(Protocol):
    async def get(self, asset_id: str) -> AssetContext | None:
        """`None` means "not in the asset inventory" — itself a signal
        (M3 §5: "unknown assets are inherently higher-attention"), not an
        error the caller needs to handle specially.
        """
        ...


class UserRepository(Protocol):
    async def get(self, user_id: str) -> ActorContext | None: ...

    async def get_by_username(self, username: str) -> ActorContext | None:
        """Some sources' mappers only populate `actor.username`, not
        `actor.user_id` (e.g. host/network sources have no IAM principal ID)
        — both lookup paths are first-class, not one derived from the other.
        """
        ...


class ThreatIntelService(Protocol):
    async def lookup(self, indicator: str) -> ThreatIntelContext:
        """`indicator` is an IP or a domain — whatever a `NormalizedEvent`'s
        `observables` carry (`events/domain/normalized_event.py`'s
        `Observable(type="ip"|"domain", value=...)`). Always returns a
        context, never `None`: an indicator absent from the feed is a real,
        meaningful answer (`IpReputation.UNKNOWN`), not a missing lookup.
        """
        ...


class GeoIpService(Protocol):
    async def resolve(self, ip: str, home_regions: tuple[str, ...]) -> GeoContext:
        """`home_regions` is the acting user's `ActorContext.normal_locations`
        — anomaly/distance are computed relative to *this* actor's baseline,
        not some global "normal," so the same IP can be anomalous for one
        user and routine for another.
        """
        ...


class MitreTechniqueRepository(Protocol):
    async def get(self, technique_id: str) -> MitreTechniqueReference | None: ...

    async def list_all(self) -> tuple[MitreTechniqueReference, ...]:
        """Powers the MITRE Heatmap dashboard (Module M34) — needs the full
        reference set, not one-at-a-time lookups.
        """
        ...


class HistoricalContextRepository(Protocol):
    async def build(self, event: NormalizedEvent) -> HistoricalContext:
        """One call, not several — `similar_event_count_24h` and the (for
        now always-empty) incident fields are naturally computed together
        against the same event, and no caller needs them separately.
        """
        ...
