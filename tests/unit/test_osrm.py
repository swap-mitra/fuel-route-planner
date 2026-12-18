import json
import re
from pathlib import Path

import pytest
import requests
import responses

from routing import osrm
from routing.osrm import RouteNotFound, RoutingError, get_route

FIXTURE = Path(__file__).parents[1] / "fixtures" / "osrm_dallas_chicago.json"
URL = re.compile(r"https://router\.project-osrm\.org/route/v1/driving/.*")
DALLAS, CHICAGO = (32.793333, -96.766513), (41.837045, -87.684939)


@pytest.fixture(autouse=True)
def no_backoff(monkeypatch):
    monkeypatch.setattr(osrm.time, "sleep", lambda s: None)


@responses.activate
def test_one_call_returns_lat_lon_points_and_miles():
    responses.get(URL, json=json.loads(FIXTURE.read_text()))
    route = get_route(DALLAS, CHICAGO)
    assert len(responses.calls) == 1
    assert "-96.766513,32.793333;-87.684939,41.837045" in responses.calls[0].request.url
    assert route.points[0] == (32.793249, -96.766417)  # GeoJSON is lon,lat
    assert route.distance_miles == pytest.approx(963.2, abs=0.1)


@responses.activate
def test_retries_once_after_server_error():
    responses.get(URL, status=503)
    responses.get(URL, json=json.loads(FIXTURE.read_text()))
    assert get_route(DALLAS, CHICAGO).distance_miles > 0
    assert len(responses.calls) == 2


@responses.activate
def test_gives_up_after_two_failures():
    responses.get(URL, body=requests.Timeout())
    responses.get(URL, status=502)
    with pytest.raises(RoutingError):
        get_route(DALLAS, CHICAGO)
    assert len(responses.calls) == 2


@responses.activate
def test_no_route_is_its_own_error():
    responses.get(URL, status=400, json={"code": "NoRoute", "message": "Impossible route"})
    with pytest.raises(RouteNotFound):
        get_route(DALLAS, CHICAGO)
    assert len(responses.calls) == 1
