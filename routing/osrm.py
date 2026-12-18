"""The one external call per route plan: a driving route from OSRM."""

import time

import requests
from django.conf import settings

from planner.types import Route

METERS_PER_MILE = 1609.344

_session = requests.Session()  # keep-alive across requests


class RoutingError(Exception):
    """OSRM failed or timed out; the caller should answer 502."""


class RouteNotFound(Exception):
    """OSRM answered, but no driving route joins the two points."""


def get_route(start: tuple[float, float], finish: tuple[float, float]) -> Route:
    """Fetch the driving route between two (lat, lon) points.

    Retries once after a short pause on timeouts, connection errors and 5xx, since the
    public demo server drops requests now and then.
    """
    coords = f"{start[1]},{start[0]};{finish[1]},{finish[0]}"
    url = f"{settings.OSRM_BASE_URL}/route/v1/driving/{coords}"
    params = {"overview": "full", "geometries": "geojson"}
    for attempt in range(2):
        try:
            response = _session.get(url, params=params, timeout=10)
        except (requests.Timeout, requests.ConnectionError) as exc:
            error = exc
        else:
            if response.status_code < 500:
                break
            error = RoutingError(f"OSRM returned HTTP {response.status_code}")
        if attempt == 0:
            time.sleep(0.5)
    else:
        raise RoutingError(f"Routing service unavailable: {error}") from error

    body = response.json()
    if body.get("code") in ("NoRoute", "NoSegment"):
        raise RouteNotFound("No driving route between these locations.")
    if response.status_code != 200 or body.get("code") != "Ok":
        raise RoutingError(f"Routing failed: {body.get('code')} {body.get('message', '')}")
    route = body["routes"][0]
    return Route(
        points=[(lat, lon) for lon, lat in route["geometry"]["coordinates"]],
        distance_miles=route["distance"] / METERS_PER_MILE,
    )
