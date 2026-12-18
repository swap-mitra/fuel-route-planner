"""Plan a route: geocode, one routing call, corridor match, optimise, shape the response."""

import time

from django.conf import settings
from django.core.cache import cache

from planner import optimizer
from planner.corridor import match
from planner.geo import thin
from routing.geocode import resolve
from routing.osrm import get_route
from stations.index import station_index


def plan_route(start, finish, start_fuel_level: float) -> dict:
    """Return the response body for a route plan.

    Raises LocationError, GeocodingUnavailable, RouteNotFound, RoutingError or
    InfeasibleRoute; the view maps them to status codes.
    """
    began = time.perf_counter()
    s_lat, s_lon, s_net = resolve(start)
    f_lat, f_lon, f_net = resolve(finish)

    # The route and its nearby stations are cached, not the plan, so every
    # start_fuel_level reuses one routing call. Stations only change on re-import,
    # which needs a restart anyway (see stations.index).
    key = f"route:{s_lat:.4f},{s_lon:.4f}:{f_lat:.4f},{f_lon:.4f}"
    routing_ms = 0.0
    cached = cache.get(key)
    cache_hit = cached is not None
    if not cache_hit:
        routing_began = time.perf_counter()
        route = get_route((s_lat, s_lon), (f_lat, f_lon))
        routing_ms = (time.perf_counter() - routing_began) * 1000
        points, markers = thin(route.points, settings.ROUTE_SPACING_MILES)
        # Markers come from the geometry; scale them to the router's road distance so
        # the last station and the finish line up.
        scale = route.distance_miles / markers[-1] if markers[-1] else 1.0
        markers = [m * scale for m in markers]
        nearby = match(
            station_index(), points, markers, settings.CORRIDOR_MILES, settings.ROUTE_SPACING_MILES
        )
        cached = (points, route.distance_miles, nearby)
        cache.set(key, cached)
    points, distance, nearby = cached

    plan = optimizer.plan(
        nearby,
        distance,
        settings.VEHICLE_RANGE_MILES,
        settings.VEHICLE_MPG,
        start_fuel_level,
        settings.FUEL_STOP_COST,
    )
    compute_ms = (time.perf_counter() - began) * 1000 - routing_ms

    return {
        "start": {"query": start, "lat": s_lat, "lon": s_lon},
        "finish": {"query": finish, "lat": f_lat, "lon": f_lon},
        "vehicle": {
            "range_miles": settings.VEHICLE_RANGE_MILES,
            "mpg": settings.VEHICLE_MPG,
            "tank_gallons": settings.VEHICLE_RANGE_MILES / settings.VEHICLE_MPG,
            "start_fuel_level": start_fuel_level,
        },
        "planning": {
            "corridor_miles": settings.CORRIDOR_MILES,
            "stop_cost_usd": settings.FUEL_STOP_COST,
        },
        "total_distance_miles": round(distance, 1),
        "total_gallons": round(plan.total_gallons, 2),
        "total_fuel_cost": round(plan.total_cost, 2),
        "fuel_stops": [
            {
                "station_id": s.route_station.station.id,
                "name": s.route_station.station.name,
                "address": s.route_station.station.address,
                "city": s.route_station.station.city,
                "state": s.route_station.station.state,
                "lat": s.route_station.station.lat,
                "lon": s.route_station.station.lon,
                "mile_marker": round(s.route_station.mile, 1),
                "detour_miles": round(s.route_station.detour_miles, 1),
                "price_per_gallon": round(s.route_station.station.price, 3),
                "gallons_purchased": round(s.gallons, 2),
                "cost": round(s.cost, 2),
            }
            for s in plan.stops
        ],
        "route": {
            "type": "Feature",
            "properties": {},
            "geometry": {
                "type": "LineString",
                "coordinates": [[round(lon, 5), round(lat, 5)] for lat, lon in points],
            },
        },
        "meta": {
            "routing_calls": 0 if cache_hit else 1,
            "cache_hit": cache_hit,
            "geocoding_calls": s_net + f_net,
            "stations_in_corridor": len(nearby),
            "routing_ms": round(routing_ms),
            "compute_ms": round(compute_ms),
        },
    }
