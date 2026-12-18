"""Choose where to buy fuel, and how much, to finish the route at the lowest cost."""

import math

from planner.types import Plan, RouteStation, Stop

_EPS = 1e-9


class InfeasibleRoute(Exception):
    """Some stretch of the route is longer than a full tank can cover."""

    def __init__(self, from_mile: float, to_mile: float):
        self.from_mile, self.to_mile = from_mile, to_mile
        super().__init__(
            f"No fuel station reachable between mile {from_mile:.1f} and mile {to_mile:.1f}."
        )


def plan(
    stations: list[RouteStation],
    distance: float,
    range_miles: float,
    mpg: float,
    start_fuel: float = 1.0,
) -> Plan:
    """Greedy fuel plan over stations sorted by mile marker.

    At each station: if a cheaper station is within a full tank's range, buy just
    enough to reach the first one. Otherwise, if the finish is in range, buy just
    enough to finish. Otherwise fill up and go to the cheapest station in range.
    This is optimal for a fixed route (each gallon is bought at the cheapest price
    available while it is still in the tank). Fuel is tracked in miles of range.

    `start_fuel` is the starting tank as a fraction of full. Fuel cannot be bought at
    the start point itself, only at stations.
    """
    pos, fuel, price = 0.0, start_fuel * range_miles, math.inf  # at start, nothing for sale
    here: RouteStation | None = None
    i, n = 0, len(stations)  # stations[i:] are ahead of the current position
    stops: list[Stop] = []

    def buy(miles: float) -> None:
        nonlocal fuel
        if miles > _EPS and here is not None:
            gallons = miles / mpg
            stops.append(Stop(here, gallons, gallons * here.station.price))
            fuel += miles

    while True:
        reach = pos + (range_miles if here else fuel)
        in_range = []
        k = i
        while k < n and stations[k].mile <= min(reach, distance):
            in_range.append(k)
            k += 1
        cheaper = next((k for k in in_range if stations[k].station.price < price), None)

        if cheaper is None and distance <= reach:
            buy(distance - pos - fuel)
            break
        if cheaper is not None:
            target = cheaper
            buy(stations[target].mile - pos - fuel)
        elif in_range:
            # Nothing cheaper ahead: fill up here, then go to the cheapest in range
            # (the farthest on a tie, for fewer stops).
            target = min(in_range, key=lambda k: (stations[k].station.price, -k))
            buy(range_miles - fuel)
        else:
            raise InfeasibleRoute(pos, stations[i].mile if i < n else distance)

        here = stations[target]
        fuel -= here.mile - pos
        pos, price, i = here.mile, here.station.price, target + 1

    return Plan(stops=stops, total_gallons=distance / mpg, total_cost=sum(s.cost for s in stops))
