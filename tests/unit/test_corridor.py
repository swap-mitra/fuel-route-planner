import pytest

from planner.corridor import match
from planner.geo import MILES_PER_DEG_LAT, thin
from planner.index import StationIndex
from planner.types import Station

# A straight route due north along longitude -100, from 35N for about 138 miles.
ROUTE = [(35.0 + i * 0.002, -100.0) for i in range(1001)]


def station(id, miles_north, miles_east):
    lat = 35.0 + miles_north / MILES_PER_DEG_LAT
    lon = -100.0 + miles_east / (MILES_PER_DEG_LAT * 0.819)  # cos(35 degrees)
    return Station(id, f"S{id}", "", "", "TX", lat, lon, 3.0)


def run(stations, corridor=5.0):
    points, markers = thin(ROUTE, 0.5)
    return match(StationIndex(stations), points, markers, corridor, 0.5)


def test_on_route_station_gets_its_mile_marker():
    [rs] = run([station(1, 60, 0)])
    assert rs.mile == pytest.approx(60, abs=0.1)
    assert rs.detour_miles == pytest.approx(0, abs=0.01)


def test_off_route_inside_corridor_reports_detour():
    [rs] = run([station(1, 30, 3)])
    assert rs.mile == pytest.approx(30, abs=0.1)
    assert rs.detour_miles == pytest.approx(3, abs=0.05)


def test_beyond_corridor_or_past_the_ends_is_excluded():
    assert (
        run([station(1, 30, 6), station(2, 30, -6), station(3, -10, 0), station(4, 150, 0)]) == []
    )


def test_results_sorted_by_mile():
    matched = run([station(1, 100, 1), station(2, 10, -1), station(3, 50, 0)])
    assert [rs.station.id for rs in matched] == [2, 3, 1]


def test_corridor_width_is_respected():
    assert run([station(1, 30, 3)], corridor=2.0) == []
