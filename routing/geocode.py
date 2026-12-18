"""Geocoding through Nominatim, for places the Census gazetteer does not list."""

import requests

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
