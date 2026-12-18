"""Grid spatial index so route matching only looks at stations near the route."""

import math
from collections import defaultdict
from collections.abc import Iterable

from planner.types import Station


class StationIndex:
    """Buckets stations into lat/lon cells of `cell_deg` degrees.

    A 0.25 degree cell is about 17 by 14 miles in the contiguous US, so a 5-mile
    corridor around a route touches only a few cells per route point.
    """

    def __init__(self, stations: Iterable[Station], cell_deg: float = 0.25):
        self.cell_deg = cell_deg
        self._cells: dict[tuple[int, int], list[Station]] = defaultdict(list)
        self._count = 0
        for station in stations:
            self._cells[self._cell(station.lat, station.lon)].append(station)
            self._count += 1

    def __len__(self) -> int:
        return self._count

    def _cell(self, lat: float, lon: float) -> tuple[int, int]:
        return math.floor(lat / self.cell_deg), math.floor(lon / self.cell_deg)

    def in_bbox(self, min_lat: float, min_lon: float, max_lat: float, max_lon: float):
        """Yield every station inside the box (edges included)."""
        lo_row, lo_col = self._cell(min_lat, min_lon)
        hi_row, hi_col = self._cell(max_lat, max_lon)
        for row in range(lo_row, hi_row + 1):
            for col in range(lo_col, hi_col + 1):
                for s in self._cells.get((row, col), ()):
                    if min_lat <= s.lat <= max_lat and min_lon <= s.lon <= max_lon:
                        yield s
