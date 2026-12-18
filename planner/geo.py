"""Distances on the Earth's surface in miles, and polyline helpers. Points are (lat, lon)."""

import math

EARTH_RADIUS_MILES = 3958.8
MILES_PER_DEG_LAT = math.pi * EARTH_RADIUS_MILES / 180  # about 69.1

Point = tuple[float, float]


def haversine_miles(a: Point, b: Point) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    )
    return 2 * EARTH_RADIUS_MILES * math.asin(math.sqrt(h))


def point_segment(p: Point, a: Point, b: Point) -> tuple[float, float]:
    """Distance in miles from p to segment ab, and how far along ab (0 to 1) the closest
    point lies. Uses a flat projection centred on p, accurate at corridor scale."""
    kx = MILES_PER_DEG_LAT * math.cos(math.radians(p[0]))
    ax, ay = (a[1] - p[1]) * kx, (a[0] - p[0]) * MILES_PER_DEG_LAT
    bx, by = (b[1] - p[1]) * kx, (b[0] - p[0]) * MILES_PER_DEG_LAT
    dx, dy = bx - ax, by - ay
    length_sq = dx * dx + dy * dy
    t = 0.0 if length_sq == 0 else min(1.0, max(0.0, -(ax * dx + ay * dy) / length_sq))
    return math.hypot(ax + t * dx, ay + t * dy), t


def thin(points: list[Point], spacing_miles: float) -> tuple[list[Point], list[float]]:
    """Keep a point once the line has run `spacing_miles` past the last kept one (the end
    is always kept). Returns the kept points and each one's distance along the full line.

    Every dropped point lies within `spacing_miles` of the kept point before it, so the
    thinned line stays within that distance of the road. One O(n) pass: Douglas-Peucker took about
    160 ms on a 34k-point coast-to-coast route, this takes a fraction of that.
    Consecutive points are metres apart, so a flat-earth step is accurate here.
    """
    kept, markers = [points[0]], [0.0]
    total = since_kept = 0.0
    (lat0, lon0), last = points[0], len(points) - 1
    for i in range(1, last + 1):
        lat, lon = points[i]
        dx = (lon - lon0) * MILES_PER_DEG_LAT * math.cos(math.radians(lat))
        dy = (lat - lat0) * MILES_PER_DEG_LAT
        step = math.sqrt(dx * dx + dy * dy)
        total += step
        since_kept += step
        if since_kept >= spacing_miles or i == last:
            kept.append(points[i])
            markers.append(total)
            since_kept = 0.0
        lat0, lon0 = lat, lon
    return kept, markers
