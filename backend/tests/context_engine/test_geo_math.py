from __future__ import annotations

from soc_platform.context_engine.domain.geo_math import haversine_km


class TestHaversineKm:
    def test_distance_from_a_point_to_itself_is_zero(self) -> None:
        assert haversine_km(39.0438, -77.4874, 39.0438, -77.4874) == 0.0

    def test_symmetric(self) -> None:
        a = haversine_km(39.0438, -77.4874, 55.7558, 37.6173)
        b = haversine_km(55.7558, 37.6173, 39.0438, -77.4874)
        assert a == b

    def test_ashburn_to_moscow_is_roughly_right(self) -> None:
        # Real-world great-circle distance Ashburn VA <-> Moscow is ~7,800km.
        distance = haversine_km(39.0438, -77.4874, 55.7558, 37.6173)
        assert 7500 < distance < 8100

    def test_short_distance_within_same_metro_area(self) -> None:
        # Two points ~50km apart shouldn't come back looking like impossible
        # travel.
        distance = haversine_km(39.0438, -77.4874, 38.9072, -77.0369)
        assert distance < 100
