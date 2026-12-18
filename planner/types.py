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


@dataclass(frozen=True, slots=True)
class Stop:
    route_station: RouteStation
    gallons: float
    cost: float


@dataclass(frozen=True, slots=True)
class Plan:
    stops: list[Stop]
    total_gallons: float  # fuel burned over the whole trip
    total_cost: float  # fuel bought on the way (the starting tank is not charged)
