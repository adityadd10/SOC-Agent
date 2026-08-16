from __future__ import annotations

from soc_platform.context_engine.infrastructure.geoip_mock import MockGeoIpService
from soc_platform.generator.infrastructure.fixtures import SUSPICIOUS_IP_BY_COUNTRY


class TestMockGeoIpService:
    async def test_ip_in_actors_home_region_is_not_anomalous(self) -> None:
        service = MockGeoIpService()
        # 52.20.x.y falls in us-east-1's octet base
        # (generator/infrastructure/fixtures.py's HOME_IP_OCTET_BASE).
        result = await service.resolve("52.20.10.5", home_regions=("us-east-1",))
        assert result.country == "US"
        assert result.distance_from_normal_km == 0.0
        assert result.is_anomalous_location is False

    async def test_ip_in_a_different_known_region_than_home_is_far_and_anomalous(self) -> None:
        service = MockGeoIpService()
        # 13.112.x.y is ap-northeast-1 (Tokyo); home is us-east-1 (Ashburn).
        result = await service.resolve("13.112.10.5", home_regions=("us-east-1",))
        assert result.country == "JP"
        assert result.distance_from_normal_km is not None
        assert result.distance_from_normal_km > 1500
        assert result.is_anomalous_location is True

    async def test_suspicious_country_ip_resolves_far_and_anomalous(self) -> None:
        service = MockGeoIpService()
        ip = SUSPICIOUS_IP_BY_COUNTRY["RU"]
        result = await service.resolve(ip, home_regions=("us-east-1",))
        assert result.country == "RU"
        assert result.city == "Moscow"
        assert result.is_anomalous_location is True

    async def test_unresolvable_ip_returns_all_none_and_not_anomalous(self) -> None:
        service = MockGeoIpService()
        result = await service.resolve("203.0.113.250", home_regions=("us-east-1",))
        assert result.country is None
        assert result.distance_from_normal_km is None
        assert result.is_anomalous_location is False

    async def test_no_home_regions_resolves_geo_but_skips_distance(self) -> None:
        service = MockGeoIpService()
        result = await service.resolve("52.20.10.5", home_regions=())
        assert result.country == "US"
        assert result.distance_from_normal_km is None
        assert result.is_anomalous_location is False

    async def test_closest_of_multiple_home_regions_is_used(self) -> None:
        service = MockGeoIpService()
        # Actor "normally" logs in from both Tokyo and Ashburn; an IP
        # resolving to Tokyo should be judged against the Tokyo baseline
        # (distance ~0), not flagged anomalous just because Ashburn is far.
        result = await service.resolve(
            "13.112.10.5", home_regions=("us-east-1", "ap-northeast-1")
        )
        assert result.distance_from_normal_km == 0.0
        assert result.is_anomalous_location is False
