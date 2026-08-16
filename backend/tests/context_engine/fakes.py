"""Test doubles implementing context_engine's ports (domain/ports.py) — what
makes `BuildContextUseCase` testable without a live Postgres or the real
mock TI/GeoIP services, mirroring tests/generator/fakes.py's and
tests/normalization/fakes.py's role for their own use cases.
"""

from __future__ import annotations

from soc_platform.context_engine.domain.models import (
    ActorContext,
    AssetContext,
    GeoContext,
    HistoricalContext,
    IpReputation,
    ThreatIntelContext,
)
from soc_platform.events.domain.normalized_event import NormalizedEvent


class FakeAssetRepository:
    def __init__(self, assets: dict[str, AssetContext] | None = None) -> None:
        self._assets = assets or {}

    async def get(self, asset_id: str) -> AssetContext | None:
        return self._assets.get(asset_id)


class FakeUserRepository:
    def __init__(self, users_by_id: dict[str, ActorContext] | None = None) -> None:
        self._by_id = users_by_id or {}
        self._by_username = {u.username: u for u in self._by_id.values()}

    async def get(self, user_id: str) -> ActorContext | None:
        return self._by_id.get(user_id)

    async def get_by_username(self, username: str) -> ActorContext | None:
        return self._by_username.get(username)


class FakeThreatIntelService:
    def __init__(self, malicious_indicators: set[str] | None = None) -> None:
        self._malicious = malicious_indicators or set()
        self.looked_up: list[str] = []

    async def lookup(self, indicator: str) -> ThreatIntelContext:
        self.looked_up.append(indicator)
        if indicator in self._malicious:
            return ThreatIntelContext(
                ip_reputation=IpReputation.MALICIOUS, known_malicious=True, sources=("fake",)
            )
        return ThreatIntelContext(ip_reputation=IpReputation.UNKNOWN, known_malicious=False)


class FakeGeoIpService:
    def __init__(self, anomalous_ips: set[str] | None = None) -> None:
        self._anomalous = anomalous_ips or set()
        self.resolved: list[tuple[str, tuple[str, ...]]] = []

    async def resolve(self, ip: str, home_regions: tuple[str, ...]) -> GeoContext:
        self.resolved.append((ip, home_regions))
        anomalous = ip in self._anomalous
        return GeoContext(
            country="ZZ",
            city="Nowhere",
            lat=0.0,
            lon=0.0,
            distance_from_normal_km=9999.0 if anomalous else 0.0,
            is_anomalous_location=anomalous,
        )


class FakeHistoricalContextRepository:
    def __init__(self, count: int = 0) -> None:
        self._count = count
        self.calls: list[NormalizedEvent] = []

    async def build(self, event: NormalizedEvent) -> HistoricalContext:
        self.calls.append(event)
        return HistoricalContext(similar_event_count_24h=self._count)
