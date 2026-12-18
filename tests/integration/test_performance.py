"""Coast-to-coast compute budget (SDD NFR-2 and NFR-4) on the real station data."""

import gzip
import io
import json
import math
import re
import time
from pathlib import Path

import pytest
import responses
from django.core.cache import cache
from django.core.management import call_command
from rest_framework.test import APIClient

from stations.index import station_index

FIXTURE = Path(__file__).parents[1] / "fixtures" / "osrm_los_angeles_new_york.json.gz"
OSRM_URL = re.compile(r"https://router\.project-osrm\.org/route/v1/driving/.*")
BODY = {"start": "Los Angeles, CA", "finish": "New York, NY"}


@pytest.fixture
def real_stations(db):
    call_command("load_cities", verbosity=0)
    call_command("load_fuel_stations", stdout=io.StringIO())
    station_index.cache_clear()
    cache.clear()
    station_index()  # loaded at startup in production (config/wsgi.py)
    yield
    station_index.cache_clear()
    cache.clear()


@responses.activate
def test_coast_to_coast_within_compute_budget(real_stations):
    responses.get(OSRM_URL, json=json.loads(gzip.decompress(FIXTURE.read_bytes())))
    client = APIClient()

    cold = client.post("/api/v1/route-plan/", BODY, format="json").json()
    # Best of three, so a busy machine (CI, a laptop starting Docker) does not fail a
    # budget the code meets: typical cached requests take 20 to 35 ms.
    warm_ms = math.inf
    for _ in range(3):
        started = time.perf_counter()
        warm = client.post("/api/v1/route-plan/", BODY, format="json").json()
        warm_ms = min(warm_ms, (time.perf_counter() - started) * 1000)

    assert len(responses.calls) == 1
    assert cold["total_distance_miles"] == pytest.approx(2811.1, abs=0.1)
    assert len(cold["fuel_stops"]) >= 6  # 2,811 miles on a 500-mile tank
    assert cold["meta"]["compute_ms"] < 150  # NFR-2, excludes the routing call
    assert warm["meta"]["cache_hit"] and warm_ms < 50  # NFR-4, whole request
