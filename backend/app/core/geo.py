"""Geospatial distance utilities using the Haversine formula."""

import math

EARTH_RADIUS_KM = 6371.0
DEFAULT_MIN_DISTANCE_KM = 5.0


def raw_haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate great-circle distance in kilometers between two WGS84 coordinates."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return EARTH_RADIUS_KM * c


def haversine_km(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
    min_distance_km: float = DEFAULT_MIN_DISTANCE_KM,
) -> float:
    """Calculate Haversine distance in km with an intra-town floor (default 5.0 km)."""
    distance = raw_haversine_km(lat1, lon1, lat2, lon2)
    return max(distance, min_distance_km)
