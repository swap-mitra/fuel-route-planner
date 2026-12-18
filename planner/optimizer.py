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
    stop_cost: float = 0.0,
) -> Plan:
    """Cheapest fuel plan over stations sorted by mile marker.

    Minimises fuel spend plus `stop_cost` per stop. The stop cost stands for the
    driver's time, so the plan skips a top-up that saves less than it costs. It counts
    only in planning: `Plan.total_cost` is fuel money alone.

    Exact search, based on a known property of this problem (Khuller, Malekian and
    Mestre, "To fill or not to fill", 2007). Some optimal plan buys, at every stop,
    either a full tank or just enough to reach its next stop. So a stop is only
    reached with an empty tank, with the starting fuel left over, or with a full
    tank less the distance from an earlier stop. That gives a few arrival levels per
    station rather than a continuum. Levels that cost more and carry less fuel than
    another are dropped.

    `start_fuel` is the starting tank as a fraction of full. Fuel cannot be bought at
    the start point itself, only at stations.
    """
    full, start = range_miles, start_fuel * range_miles  # fuel is tracked in miles
    stations = _cheapest_per_mile(stations)
    _check_reachable(stations, distance, full, start)
    if distance <= start:
        return Plan(stops=[], total_gallons=distance / mpg, total_cost=0.0)

    n = len(stations)
    miles = [s.mile for s in stations]
    per_mile = [s.station.price / mpg for s in stations]  # fuel cost per mile of range
    # arrivals[k] maps fuel on arrival at station k -> (planning cost so far, how we got
    # here). "How" is (previous stop index, its arrival fuel, miles bought there) or None.
    arrivals: list[dict[float, tuple[float, tuple | None]]] = [{} for _ in range(n)]

    def arrive(k: int, fuel: float, cost: float, how: tuple | None) -> None:
        if fuel not in arrivals[k] or cost < arrivals[k][fuel][0]:
            arrivals[k][fuel] = (cost, how)

    for k in range(n):
        if miles[k] <= start:
            arrive(k, start - miles[k], 0.0, None)

    best_cost, best_end = math.inf, None  # best_end: (station, arrival fuel, miles bought)
    for k in range(n):
        if not arrivals[k]:
            continue
        # Keep the Pareto front: an arrival level is useful only if no level with at
        # least as much fuel is at most as expensive.
        front, cheapest = [], math.inf
        for fuel in sorted(arrivals[k], reverse=True):
            cost = arrivals[k][fuel][0]
            if cost < cheapest:
                front.append((fuel, cost))
                cheapest = cost
        arrivals[k] = {fuel: arrivals[k][fuel] for fuel, _ in front}

        left = distance - miles[k]
        ahead = range(k + 1, n)
        for fuel, cost in front:
            if left <= fuel:  # drive through to the finish without stopping
                total, bought = cost, 0.0
            elif left <= full:  # stop here for just enough to finish
                total, bought = cost + stop_cost + (left - fuel) * per_mile[k], left - fuel
            else:
                continue
            if total < best_cost:
                best_cost, best_end = total, (k, fuel, bought)

        # Stop here for just enough to reach a later station empty. That costs
        # cost - fuel * price + gap * price, so for each station ahead only the arrival
        # level with the lowest (cost - fuel * price) among those below the gap matters.
        # Stations ahead have growing gaps, so one sweep up the levels finds it.
        rising = front[::-1]
        best_key, best_fuel, i = math.inf, 0.0, 0
        for j in ahead:
            gap = miles[j] - miles[k]
            if gap > full:
                break
            while i < len(rising) and rising[i][0] < gap - _EPS:
                fuel, cost = rising[i]
                if cost - fuel * per_mile[k] < best_key:
                    best_key, best_fuel = cost - fuel * per_mile[k], fuel
                i += 1
            if best_key < math.inf:
                arrive(
                    j,
                    0.0,
                    best_key + stop_cost + gap * per_mile[k],
                    (k, best_fuel, gap - best_fuel),
                )

        # Stop here and fill up, from whichever arrival level makes that cheapest.
        fill_cost, fill_from = min(
            (cost + stop_cost + (full - fuel) * per_mile[k], fuel) for fuel, cost in front
        )
        if full - fill_from > _EPS:
            for j in ahead:
                gap = miles[j] - miles[k]
                if gap > full:
                    break
                arrive(j, full - gap, fill_cost, (k, fill_from, full - fill_from))

    stops: list[Stop] = []
    k, fuel, bought = best_end
    while True:
        if bought > _EPS:
            gallons = bought / mpg
            stops.append(Stop(stations[k], gallons, gallons * stations[k].station.price))
        how = arrivals[k][fuel][1]
        if how is None:
            break
        k, fuel, bought = how
    stops.reverse()
    return Plan(stops=stops, total_gallons=distance / mpg, total_cost=sum(s.cost for s in stops))


def _cheapest_per_mile(stations: list[RouteStation]) -> list[RouteStation]:
    """Stations in the same city share a centroid and so a mile marker; at one mile only
    the cheapest can be worth a stop."""
    kept: list[RouteStation] = []
    for s in stations:
        if kept and kept[-1].mile == s.mile:
            if s.station.price < kept[-1].station.price:
                kept[-1] = s
        else:
            kept.append(s)
    return kept


def _check_reachable(stations: list[RouteStation], distance: float, full: float, start: float):
    """Raise InfeasibleRoute at the first stretch no full tank can cover."""
    reach, last = start, 0.0
    for s in stations:
        if s.mile > distance:
            break
        if s.mile > reach:
            raise InfeasibleRoute(last, s.mile)
        reach, last = max(reach, s.mile + full), s.mile
    if distance > reach:
        raise InfeasibleRoute(last, distance)
