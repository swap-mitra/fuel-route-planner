import re

from rest_framework import serializers

_COORDS = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$")


class LocationField(serializers.Field):
    """A "City, ST" string, a "lat,lon" string, or a {"lat": .., "lon": ..} object."""

    default_error_messages = {
        "invalid": 'Expected "City, ST", "lat,lon" or {{"lat": <number>, "lon": <number>}}.',
    }

    def to_internal_value(self, data):
        if isinstance(data, str) and data.strip():
            coords = _COORDS.match(data)
            if coords:
                return {"lat": float(coords[1]), "lon": float(coords[2])}
            return data.strip()
        if isinstance(data, dict) and set(data) == {"lat", "lon"}:
            values = data["lat"], data["lon"]
            if all(isinstance(v, int | float) and not isinstance(v, bool) for v in values):
                return {"lat": float(values[0]), "lon": float(values[1])}
        self.fail("invalid")

    def to_representation(self, value):
        return value


def location_param(value: str | dict) -> str:
    """The query-string form of a validated location, for links to the map page."""
    return f"{value['lat']},{value['lon']}" if isinstance(value, dict) else value


class RoutePlanRequest(serializers.Serializer):
    start = LocationField()
    finish = LocationField()
    start_fuel_level = serializers.FloatField(min_value=0.0, max_value=1.0, default=1.0)
