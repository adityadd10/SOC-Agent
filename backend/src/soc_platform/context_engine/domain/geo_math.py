"""Pure geographic math — no I/O, no reference data, just the formula. Kept
separate from `infrastructure/geoip_mock.py`'s region/country coordinate
tables so the distance calculation itself is testable without any mock data
at all, and swappable later (a real GeoIP provider, Module M19's mock) without
ever touching this function.
"""

from __future__ import annotations

import math

_EARTH_RADIUS_KM = 6371.0


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance between two lat/lon points, in kilometers —
    the standard formula, accurate enough for an "is this login impossibly
    far from home" signal (docs/architecture/03-event-schemas.md §5's
    `distance_from_normal_km`), not survey-grade precision.
    """
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)

    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return _EARTH_RADIUS_KM * c
