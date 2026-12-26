"""Delivery ETA estimation using prep time + Haversine travel estimate."""

from __future__ import annotations

import math
from dataclasses import dataclass

from fastapi import status

from app.core.config import get_settings
from app.core.errors import AppError, ErrorCode

# Documented city-centre fallback coordinates for city-only profiles (e.g. eval users)
CITY_CENTRE_FALLBACKS: dict[str, tuple[float, float]] = {
    "bengaluru": (12.9716, 77.5946),
    "mumbai": (19.0760, 72.8777),
    "delhi": (28.6139, 77.2090),
    "new delhi": (28.6139, 77.2090),
    "hyderabad": (17.3850, 78.4867),
    "chennai": (13.0827, 80.2707),
    "pune": (18.5204, 73.8567),
}
def ensure_delivery_city_compatible(user_city: str,restaurant_city: str,) -> None:
    """Reject delivery requests between incompatible cities."""
    def normalize(city: str) -> str:
        value = " ".join(city.strip().lower().split())
        aliases = {
            "new delhi": "delhi",
        }
        return aliases.get(value, value)

    if normalize(user_city) != normalize(restaurant_city):
        raise AppError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            ErrorCode.VALIDATION_ERROR,
            "This restaurant does not deliver to your selected city.",
            details={
                "delivery_city": user_city,
                "restaurant_city": restaurant_city,
            },
        )




@dataclass(frozen=True)
class EtaEstimate:
    """Delivery ETA estimate with explicit approximation indicator."""

    eta_minutes: int
    prep_minutes: int
    travel_minutes: int
    distance_km: float
    eta_is_approximate: bool
    note: str


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    earth_radius_km = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)
    a = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    )
    return 2 * earth_radius_km * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def estimate_delivery_eta(
    *,
    restaurant_lat: float,
    restaurant_lng: float,
    prep_minutes: int,
    user_lat: float | None,
    user_lng: float | None,
    user_city: str,
) -> EtaEstimate:
    """Compute ETA = prep_minutes + estimated travel time.

    Marks `eta_is_approximate=True` when falling back to city-centre coordinates
    (no road-routing precision claimed).
    """
    if prep_minutes <= 0:
        raise AppError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            ErrorCode.VALIDATION_ERROR,
            "prep_minutes must be positive.",
        )

    if user_lat is not None and user_lng is not None:
        dest_lat, dest_lng = user_lat, user_lng
        used_fallback = False
        note = "Estimated using restaurant and user coordinates; road conditions may vary."
    else:
        fallback = CITY_CENTRE_FALLBACKS.get(" ".join(user_city.split()).lower())
        if fallback is None:
            raise AppError(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                ErrorCode.VALIDATION_ERROR,
                f"Cannot estimate ETA: no coordinates and unsupported fallback city '{user_city}'.",
                details={"city": user_city},
            )
        dest_lat, dest_lng = fallback
        used_fallback = True
        note = (
            "Approximate ETA calculated using city-centre fallback coordinates; "
            "add a delivery address with coordinates for a closer estimate."
        )

    settings = get_settings()
    distance_km = _haversine_km(restaurant_lat, restaurant_lng, dest_lat, dest_lng)
    raw_travel = round((distance_km / settings.eta_average_speed_kmh) * 60)
    travel_minutes = max(settings.eta_min_travel_minutes, int(raw_travel))
    return EtaEstimate(
        eta_minutes=prep_minutes + travel_minutes,
        prep_minutes=prep_minutes,
        travel_minutes=travel_minutes,
        distance_km=round(distance_km, 2),
        eta_is_approximate=used_fallback,
        note=note,
    )
