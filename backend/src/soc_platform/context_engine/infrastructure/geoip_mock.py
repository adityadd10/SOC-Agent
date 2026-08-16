"""The only concrete `GeoIpService` (domain/ports.py) in v1 — a mocked
lookup (docs/architecture/01-system-architecture.md §6's "mocked feeds in
v1" decision), resolving exactly the IP shapes
`generator/infrastructure/fixtures.py` actually produces
(`HOME_IP_OCTET_BASE`-prefixed "normal" IPs, `SUSPICIOUS_IP_BY_COUNTRY`
"attacker" IPs) against real-world coordinates, rather than a fabricated
GeoIP database. Region/country coordinates below are real, well-known public
facts (AWS's own published region locations; national capitals) — not
invented, though not independently re-verified against a live source the way
M16's OCSF UIDs or this module's MITRE data were, since there's no
authoritative "AWS region physical coordinates" API to fetch from.
"""

from __future__ import annotations

from dataclasses import dataclass

from soc_platform.context_engine.domain.geo_math import haversine_km
from soc_platform.context_engine.domain.models import GeoContext
from soc_platform.generator.infrastructure.fixtures import (
    HOME_IP_OCTET_BASE,
    SUSPICIOUS_IP_BY_COUNTRY,
)

# An event further than this from every one of the actor's normal regions is
# flagged anomalous — comfortably beyond same-continent business travel, well
# short of the ~8,000-9,000km an actual impossible-travel case produces here.
_ANOMALY_THRESHOLD_KM = 1500.0


@dataclass(frozen=True, slots=True)
class _GeoPoint:
    country: str
    city: str
    lat: float
    lon: float


# AWS's own published physical locations for the regions
# generator/infrastructure/fixtures.py uses.
_REGION_GEO: dict[str, _GeoPoint] = {
    "us-east-1": _GeoPoint("US", "Ashburn", 39.0438, -77.4874),
    "us-west-2": _GeoPoint("US", "Boardman", 45.8399, -119.7006),
    "eu-west-1": _GeoPoint("IE", "Dublin", 53.3498, -6.2603),
    "eu-central-1": _GeoPoint("DE", "Frankfurt", 50.1109, 8.6821),
    "ap-northeast-1": _GeoPoint("JP", "Tokyo", 35.6762, 139.6503),
    "sa-east-1": _GeoPoint("BR", "São Paulo", -23.5505, -46.6333),
}

# National capitals for the "attacker" countries in
# generator/infrastructure/fixtures.py's SUSPICIOUS_IP_BY_COUNTRY.
_COUNTRY_GEO: dict[str, _GeoPoint] = {
    "RU": _GeoPoint("RU", "Moscow", 55.7558, 37.6173),
    "KP": _GeoPoint("KP", "Pyongyang", 39.0392, 125.7625),
    "IR": _GeoPoint("IR", "Tehran", 35.6892, 51.3890),
    "RO": _GeoPoint("RO", "Bucharest", 44.4268, 26.1025),
    "VN": _GeoPoint("VN", "Hanoi", 21.0278, 105.8342),
}

_IP_TO_COUNTRY: dict[str, str] = {ip: country for country, ip in SUSPICIOUS_IP_BY_COUNTRY.items()}


def _resolve_point(ip: str) -> _GeoPoint | None:
    if ip in _IP_TO_COUNTRY:
        return _COUNTRY_GEO[_IP_TO_COUNTRY[ip]]

    octets = ip.split(".")
    if len(octets) != 4:
        return None
    try:
        a, b = int(octets[0]), int(octets[1])
    except ValueError:
        return None

    for region, (region_a, region_b) in HOME_IP_OCTET_BASE.items():
        if (a, b) == (region_a, region_b):
            return _REGION_GEO[region]
    return None


class MockGeoIpService:
    async def resolve(self, ip: str, home_regions: tuple[str, ...]) -> GeoContext:
        point = _resolve_point(ip)
        if point is None:
            return GeoContext(
                country=None,
                city=None,
                lat=None,
                lon=None,
                distance_from_normal_km=None,
                is_anomalous_location=False,
            )

        home_points = [_REGION_GEO[r] for r in home_regions if r in _REGION_GEO]
        if not home_points:
            # No baseline for this actor — a resolved location with nothing
            # to compare it against, not an anomaly by default.
            return GeoContext(
                country=point.country,
                city=point.city,
                lat=point.lat,
                lon=point.lon,
                distance_from_normal_km=None,
                is_anomalous_location=False,
            )

        distance = min(
            haversine_km(point.lat, point.lon, home.lat, home.lon) for home in home_points
        )
        return GeoContext(
            country=point.country,
            city=point.city,
            lat=point.lat,
            lon=point.lon,
            distance_from_normal_km=round(distance, 1),
            is_anomalous_location=distance > _ANOMALY_THRESHOLD_KM,
        )
