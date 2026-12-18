import functools
import math
import random

import pytest

from planner.optimizer import InfeasibleRoute, plan
from planner.types import RouteStation, Station


def stations(*mile_prices):
    return [
        RouteStation(Station(i, f"S{i}", "", "", "TX", 0, 0, price), mile, 0.0)
        for i, (mile, price) in enumerate(mile_prices)
    ]


def bought(result):
    return [(s.route_station.mile, round(s.gallons, 6)) for s in result.stops]


def test_short_route_on_starting_tank_needs_no_stops():
    result = plan(stations((100, 3.0)), distance=400, range_miles=500, mpg=10)
    assert result.stops == [] and result.total_cost == 0
    assert result.total_gallons == 40


def test_exactly_one_tank_is_reachable():
    assert plan([], distance=500, range_miles=500, mpg=10).stops == []


def test_infeasible_gap_reports_where():
    with pytest.raises(InfeasibleRoute) as err:
        plan(stations((300, 3.0), (900, 3.0)), distance=1000, range_miles=500, mpg=10)
    assert (err.value.from_mile, err.value.to_mile) == (300, 900)


def test_buys_only_enough_to_reach_cheaper_station_ahead():
    # Empty tank on arrival at mile 500 (price 4). Mile 600 is cheaper: buy 100 miles'
    # worth to get there, then enough at 3.0 to finish.
    result = plan(stations((500, 4.0), (600, 3.0)), distance=1000, range_miles=500, mpg=10)
    assert bought(result) == [(500, 10.0), (600, 40.0)]
    assert result.total_cost == pytest.approx(10 * 4.0 + 40 * 3.0)


def test_fills_up_when_current_station_is_cheapest_in_range():
    # Mile 100 is cheapest: top up the 100 miles used getting there (10 gallons), then
    # skip the dearer mile 400 and stop at mile 600 for the rest.
    result = plan(
        stations((100, 2.0), (400, 5.0), (600, 4.0)), distance=1100, range_miles=500, mpg=10
    )
    assert bought(result) == [(100, 10.0), (600, 50.0)]


def test_zero_distance():
    result = plan(stations((0, 3.0)), distance=0, range_miles=500, mpg=10)
    assert result.stops == [] and result.total_gallons == 0


def test_empty_start_tank_must_buy_at_mile_zero():
    result = plan(stations((0, 3.0)), distance=200, range_miles=500, mpg=10, start_fuel=0)
    assert bought(result) == [(0, 20.0)]


def test_stop_cost_merges_a_small_top_up():
    # Free stops: fill at mile 300 (3.00) and top up 10 gallons at mile 500 (3.01).
    # A $5 stop is worth more than the 30 cents that top-up saves, so buy it all at 500.
    route = stations((300, 3.00), (500, 3.01))
    free = plan(route, distance=900, range_miles=500, mpg=10)
    assert bought(free) == [(300, 30.0), (500, 10.0)]
    costly = plan(route, distance=900, range_miles=500, mpg=10, stop_cost=5.0)
    assert bought(costly) == [(500, 40.0)]
    assert costly.total_cost == pytest.approx(40 * 3.01)  # fuel only, no stop cost


def test_stations_sharing_a_mile_offer_only_the_cheapest():
    result = plan(stations((300, 3.5), (300, 3.0), (300, 3.2)), 600, 500, 10)
    assert [s.route_station.station.price for s in result.stops] == [3.0]


def brute_force_cost(stops, distance, capacity, start_fuel, stop_cost):
    """Exhaustive search over whole units bought at each station (mpg 1), with
    `stop_cost` per purchase. Integer data means the optimiser also buys whole units
    (full tanks or exact gaps), so the two optima must match."""
    stops = sorted(stops)

    @functools.cache
    def best(k, fuel):  # at stops[k] with `fuel` units, min cost to finish
        mile, price = stops[k]
        result = math.inf
        for b in range(capacity - fuel + 1):
            tank = fuel + b
            spend = b * price + (stop_cost if b else 0)
            if distance - mile <= tank:
                result = min(result, spend)
            for j in range(k + 1, len(stops)):
                gap = stops[j][0] - mile
                if gap <= tank:
                    result = min(result, spend + best(j, tank - gap))
        return result

    options = [0 if distance <= start_fuel else math.inf]
    options += [best(k, start_fuel - m) for k, (m, _) in enumerate(stops) if m <= start_fuel]
    return min(options)


def planning_cost(result, stop_cost):
    return result.total_cost + stop_cost * len(result.stops)


def test_matches_exhaustive_search_on_random_routes():
    rng = random.Random(42)
    checked = 0
    for _ in range(600):
        stop_cost = rng.choice([0, 0.5, 3, 10])
        capacity = rng.randint(3, 10)
        distance = rng.randint(1, 40)
        start_fuel = rng.randint(0, capacity)
        miles = rng.sample(range(0, distance + 1), rng.randint(0, min(8, distance + 1)))
        stops = [(m, rng.randint(1, 9)) for m in miles]
        expected = brute_force_cost(stops, distance, capacity, start_fuel, stop_cost)
        try:
            result = plan(
                stations(*sorted(stops)), distance, capacity, 1, start_fuel / capacity, stop_cost
            )
            got = planning_cost(result, stop_cost)
        except InfeasibleRoute:
            got = math.inf
        assert got == pytest.approx(expected), (stops, distance, capacity, start_fuel, stop_cost)
        checked += expected != math.inf
    assert checked > 100  # enough feasible cases to mean something
