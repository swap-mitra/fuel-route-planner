import json
import re
from pathlib import Path

import pytest
import responses
from django.core.cache import cache
from rest_framework.test import APIClient

from planner.geo import thin
from routing import osrm
from stations.index import station_index
from stations.models import City, FuelStation

FIXTURE = json.loads(
    (Path(__file__).parents[1] / "fixtures" / "osrm_dallas_chicago.json").read_text()
)
OSRM_URL = re.compile(r"https://router\.project-osrm\.org/route/v1/driving/.*")
URL = "/api/v1/route-plan/"


def point_at_mile(mile):
    coords = FIXTURE["routes"][0]["geometry"]["coordinates"]
    points, markers = thin([(lat, lon) for lon, lat in coords], 0.5)
    return points[next(i for i, m in enumerate(markers) if m >= mile)]


def add_station(id, mile, price):
    lat, lon = point_at_mile(mile)
    FuelStation.objects.create(
        id=id,
        name=f"S{id}",
        address="I-44",
        city="X",
        state="OK",
        rack_id=1,
        price=price,
        lat=lat,
        lon=lon,
    )


@pytest.fixture
def world(db, monkeypatch):
    monkeypatch.setattr(osrm.time, "sleep", lambda s: None)
    for name, key, state, lat, lon in [
        ("Dallas", "DALLAS", "TX", 32.793333, -96.766513),
        ("Chicago", "CHICAGO", "IL", 41.837045, -87.684939),
    ]:
        City.objects.create(name=name, key=key, state=state, lat=lat, lon=lon, source="gazetteer")
    station_index.cache_clear()
    cache.clear()
    yield
    station_index.cache_clear()
    cache.clear()


def post(body):
    return APIClient().post(URL, body, format="json")


@responses.activate
def test_plans_cheapest_stops_with_one_routing_call(world):
    add_station(1, 290, "3.0")
    add_station(2, 430, "2.5")  # cheapest: fill up here
    add_station(3, 580, "3.5")  # top up just enough to finish
    responses.get(OSRM_URL, json=FIXTURE)

    response = post({"start": "Dallas, TX", "finish": "Chicago, IL"})

    assert response.status_code == 200, response.json()
    body = response.json()
    assert len(responses.calls) == 1
    assert body["meta"]["routing_calls"] == 1
    assert body["total_distance_miles"] == pytest.approx(963.2, abs=0.1)
    assert body["total_gallons"] == pytest.approx(96.32, abs=0.01)
    stops = body["fuel_stops"]
    assert [s["station_id"] for s in stops] == [2, 3]
    assert stops[0]["gallons_purchased"] == pytest.approx(43, abs=0.2)  # refill miles 0-430
    assert body["total_fuel_cost"] == pytest.approx(sum(s["cost"] for s in stops), abs=0.01)
    miles = [0] + [s["mile_marker"] for s in stops] + [body["total_distance_miles"]]
    assert all(b - a <= 500 for a, b in zip(miles, miles[1:], strict=False))
    assert body["route"]["geometry"]["type"] == "LineString"
    assert body["route"]["geometry"]["coordinates"][0] == [-96.76642, 32.79325]


@responses.activate
def test_accepts_coordinates(world):
    add_station(1, 300, "3.0")
    add_station(2, 600, "3.0")
    responses.get(OSRM_URL, json=FIXTURE)
    response = post(
        {"start": {"lat": 32.79, "lon": -96.77}, "finish": {"lat": 41.84, "lon": -87.68}}
    )
    assert response.status_code == 200
    assert response.json()["start"] == {
        "query": {"lat": 32.79, "lon": -96.77},
        "lat": 32.79,
        "lon": -96.77,
    }


@pytest.mark.parametrize(
    "body",
    [
        {"start": "Dallas, TX"},
        {"start": "Dallas, TX", "finish": 42},
        {"start": "Dallas, TX", "finish": {"lat": "x", "lon": 1}},
        {"start": "Dallas, TX", "finish": "Chicago, IL", "start_fuel_level": 1.5},
        {"start": "Dallas", "finish": "Chicago, IL"},
        {"start": "Atlantis, TX", "finish": "Chicago, IL"},
        {"start": {"lat": 51.5, "lon": -0.1}, "finish": "Chicago, IL"},
    ],
)
@responses.activate  # bad input never reaches the router
def test_bad_input_is_400(world, body):
    assert post(body).status_code == 400


@responses.activate
def test_gap_longer_than_a_tank_is_422(world):
    add_station(1, 100, "3.0")  # then 863 miles with nothing
    responses.get(OSRM_URL, json=FIXTURE)
    response = post({"start": "Dallas, TX", "finish": "Chicago, IL"})
    assert response.status_code == 422
    assert response.json()["gap_from_mile"] == pytest.approx(100, abs=1)


@responses.activate
def test_router_down_is_502(world):
    responses.get(OSRM_URL, status=503)
    response = post({"start": "Dallas, TX", "finish": "Chicago, IL"})
    assert response.status_code == 502
    assert len(responses.calls) == 2  # one retry, then give up


def test_invalid_location_message(world):
    response = post({"start": "Dallas, TX", "finish": 42})
    assert response.json() == {
        "finish": ['Expected "City, ST", "lat,lon" or {"lat": <number>, "lon": <number>}.']
    }


@responses.activate
def test_repeat_request_reuses_cached_route(world):
    add_station(1, 300, "3.0")
    add_station(2, 600, "3.0")
    responses.get(OSRM_URL, json=FIXTURE)
    first = post({"start": "Dallas, TX", "finish": "Chicago, IL"}).json()
    # A different starting tank still reuses the route.
    second = post({"start": "Dallas, TX", "finish": "Chicago, IL", "start_fuel_level": 0.8}).json()
    assert len(responses.calls) == 1
    assert (first["meta"]["routing_calls"], first["meta"]["cache_hit"]) == (1, False)
    assert (second["meta"]["routing_calls"], second["meta"]["cache_hit"]) == (0, True)
    assert second["route"] == first["route"]


@responses.activate
def test_map_page_reuses_the_cached_route(world):
    add_station(1, 300, "3.0")
    add_station(2, 600, "3.0")
    responses.get(OSRM_URL, json=FIXTURE)
    map_url = post({"start": "Dallas, TX", "finish": "Chicago, IL"}).json()["map_url"]
    assert (
        map_url
        == "/api/v1/route-plan/map/?start=Dallas%2C+TX&finish=Chicago%2C+IL&start_fuel_level=1.0"
    )

    page = APIClient().get(map_url)

    assert page.status_code == 200
    assert len(responses.calls) == 1  # the map cost no routing call
    assert b'id="plan"' in page.content and b"leaflet" in page.content
    # The summary is in the HTML itself, so it shows where scripts do not run.
    html = page.content.decode()
    assert "Dallas, TX to Chicago, IL" in html
    assert "S2" in html and "$3.000/gal" in html


@responses.activate
def test_map_url_carries_coordinates(world):
    add_station(1, 300, "3.0")
    add_station(2, 600, "3.0")
    responses.get(OSRM_URL, json=FIXTURE)
    body = {"start": {"lat": 32.79, "lon": -96.77}, "finish": "Chicago, IL"}
    map_url = post(body).json()["map_url"]
    assert "start=32.79%2C-96.77" in map_url
    assert APIClient().get(map_url).status_code == 200


def test_map_page_shows_errors(world):
    page = APIClient().get("/api/v1/route-plan/map/?start=Atlantis%2C+TX&finish=Chicago%2C+IL")
    assert page.status_code == 400
    assert b"Unknown city" in page.content
    assert APIClient().get("/api/v1/route-plan/map/?start=Dallas%2C+TX").status_code == 400


def test_health_reports_loaded_stations(world):
    assert APIClient().get("/health/").status_code == 503
    station_index.cache_clear()
    add_station(1, 300, "3.0")
    response = APIClient().get("/health/")
    assert (response.status_code, response.json()) == (200, {"status": "ok", "stations_loaded": 1})
