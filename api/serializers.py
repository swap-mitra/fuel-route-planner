from rest_framework import serializers


class LocationField(serializers.Field):
    """A "City, ST" string or a {"lat": .., "lon": ..} object."""

    default_error_messages = {
        "invalid": 'Expected "City, ST" or {{"lat": <number>, "lon": <number>}}.',
    }

    def to_internal_value(self, data):
        if isinstance(data, str) and data.strip():
            return data.strip()
        if isinstance(data, dict) and set(data) == {"lat", "lon"}:
            values = data["lat"], data["lon"]
            if all(isinstance(v, int | float) and not isinstance(v, bool) for v in values):
                return {"lat": float(values[0]), "lon": float(values[1])}
        self.fail("invalid")

    def to_representation(self, value):
        return value


class RoutePlanRequest(serializers.Serializer):
    start = LocationField()
    finish = LocationField()
    start_fuel_level = serializers.FloatField(min_value=0.0, max_value=1.0, default=1.0)
