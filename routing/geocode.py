"""Turn place names into coordinates: the City table first, Nominatim for the rest."""

import requests
from django.conf import settings

from stations.models import City
from stations.normalize import city_key

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"


def nominatim_lookup(city: str, state: str, user_agent: str) -> tuple[float, float] | None:
    """Return (lat, lon) for a US city, or None if Nominatim has no match in that state.

    Callers must keep to Nominatim's policy of one request per second and pass a
    User-Agent that identifies the application.
    """
    response = requests.get(
        NOMINATIM_URL,
        params={
            "q": f"{city}, {state}, USA",
            "countrycodes": "us",
            "format": "jsonv2",
            "addressdetails": 1,
            "limit": 5,
        },
        headers={"User-Agent": user_agent},
        timeout=10,
    )
    response.raise_for_status()
    for place in response.json():
        # Fuzzy matches can be another state's town ("MI" read as Mississippi) or a
        # business named after the city; either would misplace the station.
        in_state = place.get("address", {}).get("ISO3166-2-lvl4") == f"US-{state}"
        if in_state and place.get("category") in ("place", "boundary"):
            return float(place["lat"]), float(place["lon"])
    return None


# Routing is limited to the contiguous US (lat_min, lon_min, lat_max, lon_max).
CONTIGUOUS_US = (24.4, -124.9, 49.4, -66.9)


class LocationError(ValueError):
    """The input is malformed, unknown, or outside the contiguous US; the API answers 400."""


class GeocodingUnavailable(Exception):
    """Nominatim failed while resolving an input; the API answers 502."""


def resolve(location: str | dict) -> tuple[float, float, bool]:
    """Turn a "City, ST" string or a {"lat", "lon"} dict into (lat, lon, used_network).

    Cities come from the City table (Census places plus the import's Nominatim cache),
    so the common case makes no network call. Anything else goes to Nominatim, if a
    User-Agent is configured.
    """
    if isinstance(location, dict):
        lat, lon, used_network = location["lat"], location["lon"], False
    else:
        lat, lon, used_network = _resolve_city(location)
    lat_min, lon_min, lat_max, lon_max = CONTIGUOUS_US
    if not (lat_min <= lat <= lat_max and lon_min <= lon <= lon_max):
        raise LocationError(f"{location!r} is outside the contiguous USA.")
    return lat, lon, used_network


def _resolve_city(location: str) -> tuple[float, float, bool]:
    city, _, state = location.rpartition(",")
    city, state = city.strip(), state.strip().upper()
    if not city or len(state) != 2 or not state.isalpha():
        raise LocationError(f'Use "City, ST" (for example "Dallas, TX"), got {location!r}.')
    point = City.objects.filter(key=city_key(city), state=state).values_list("lat", "lon").first()
    if point:
        return *point, False
    if settings.NOMINATIM_USER_AGENT:
        # ponytail: no global 1 req/s throttle here; fine at demo traffic, add a
        # shared rate limiter (or self-host Nominatim) before real load.
        try:
            point = nominatim_lookup(city, state, settings.NOMINATIM_USER_AGENT)
        except requests.RequestException as exc:
            raise GeocodingUnavailable(f"Geocoding service unavailable: {exc}") from exc
        if point:
            return *point, True
    raise LocationError(f"Unknown city: {location!r}.")
