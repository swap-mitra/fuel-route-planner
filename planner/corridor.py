"""Find the stations close enough to the route to count as on the way."""

import math
from collections import defaultdict

from planner.geo import MILES_PER_DEG_LAT, Point, point_segment
from planner.index import StationIndex
from planner.types import RouteStation

# Grid sizing assumes the contiguous US, where a degree of longitude is never shorter
# than at 50 degrees north.
_MIN_COS_LAT = math.cos(math.radians(50))


def match(
    index: StationIndex,
    points: list[Point],
    markers: list[float],
    corridor_miles: float,
    spacing_miles: float,
) -> list[RouteStation]:
    """Stations within `corridor_miles` of the route, sorted by mile marker.

    `points` is a thinned route whose vertices are at most `spacing_miles` apart along
    the road, and `markers` gives each vertex's mile. Route vertices go into a grid with
    cells wide enough that any station within the corridor has its nearest vertex in
    its own cell or a neighbour. Only those vertices are checked, and then only the two
    segments either side of the nearest one: O(stations near the route + vertices).
    """
    reach = corridor_miles + spacing_miles
    cell_deg = reach / (MILES_PER_DEG_LAT * _MIN_COS_LAT)
    grid: dict[tuple[int, int], list[int]] = defaultdict(list)
    for i, (lat, lon) in enumerate(points):
        grid[math.floor(lat / cell_deg), math.floor(lon / cell_deg)].append(i)

    lats = [p[0] for p in points]
    lons = [p[1] for p in points]
    pad = cell_deg
    candidates = index.in_bbox(min(lats) - pad, min(lons) - pad, max(lats) + pad, max(lons) + pad)

    reach_sq, last = reach * reach, len(points) - 1
    matched = []
    for station in candidates:
        row = math.floor(station.lat / cell_deg)
        col = math.floor(station.lon / cell_deg)
        kx = MILES_PER_DEG_LAT * math.cos(math.radians(station.lat))
        nearest, nearest_sq = -1, reach_sq
        for r in (row - 1, row, row + 1):
            for c in (col - 1, col, col + 1):
                for i in grid.get((r, c), ()):
                    dx = (points[i][1] - station.lon) * kx
                    dy = (points[i][0] - station.lat) * MILES_PER_DEG_LAT
                    d = dx * dx + dy * dy
                    if d < nearest_sq:
                        nearest, nearest_sq = i, d
        if nearest == -1:
            continue
        here = (station.lat, station.lon)
        best = None
        for a in (nearest - 1, nearest):
            if 0 <= a < last:
                dist, t = point_segment(here, points[a], points[a + 1])
                if best is None or dist < best[0]:
                    best = (dist, markers[a] + t * (markers[a + 1] - markers[a]))
        if best is None:  # single-point route
            best = (math.sqrt(nearest_sq), markers[nearest])
        if best[0] <= corridor_miles:
            matched.append(RouteStation(station, mile=best[1], detour_miles=best[0]))
    matched.sort(key=lambda rs: rs.mile)
    return matched
