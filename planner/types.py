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
