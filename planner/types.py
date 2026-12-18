"""Plain data types for the planner. No Django imports, so the core logic tests fast."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Station:
    id: int
    name: str
    address: str
    city: str
    state: str
    lat: float
    lon: float
    price: float  # USD per gallon


@dataclass(frozen=True, slots=True)
class Route:
    points: list[tuple[float, float]]  # (lat, lon) along the road
    distance_miles: float  # road distance reported by the router


@dataclass(frozen=True, slots=True)
class RouteStation:
    station: Station
    mile: float  # distance along the route to the point closest to the station
    detour_miles: float  # straight-line distance from the route to the station
