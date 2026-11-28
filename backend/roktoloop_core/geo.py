"""Distance, privacy snapping and a coarse travel-time estimate.

In production the candidate search runs in PostGIS (ST_DWithin on geography);
these functions are used for ordering, the simulator, and tests.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime

EARTH_RADIUS_KM = 6371.0088


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = p2 - p1
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def snap_to_grid(lat: float, lon: float, cell_m: float = 500.0) -> tuple[float, float]:
    """Snap a point to the centre of a ~cell_m grid cell, so stored donor
    locations never reveal an exact address. Error is at most ~cell_m*0.71."""
    dlat = cell_m / 111_320.0
    dlon = cell_m / (111_320.0 * max(math.cos(math.radians(lat)), 1e-6))
    return (math.floor(lat / dlat) * dlat + dlat / 2, math.floor(lon / dlon) * dlon + dlon / 2)


def distance_band(km: float) -> str:
    """What a requester may see about a donor's distance."""
    if km < 2:
        return "<2 km"
    if km < 5:
        return "2–5 km"
    if km < 10:
        return "5–10 km"
    return "10+ km"


@dataclass(frozen=True)
class TravelModel:
    """ASSUMPTION: coarse urban speeds (km/h) by time band, chosen near published
    Dhaka bus speeds (~14 km/h peak). Tune or replace; never present as precise."""
    detour_factor: float = 1.35
    speed_peak: float = 12.0      # 08-11, 17-21
    speed_offpeak: float = 18.0
    speed_night: float = 28.0     # 22-06
    prep_minutes: float = 15.0

    def speed_at(self, when: datetime) -> float:
        h = when.hour
        if h >= 22 or h < 6:
            return self.speed_night
        if 8 <= h < 11 or 17 <= h < 21:
            return self.speed_peak
        return self.speed_offpeak

    def eta_minutes(self, km: float, when: datetime) -> float:
        return self.prep_minutes + (km * self.detour_factor) / self.speed_at(when) * 60.0
