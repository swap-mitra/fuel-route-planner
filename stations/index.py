"""Process-wide station index, loaded from the database on first use."""

import functools

from planner.index import StationIndex
from planner.types import Station
from stations.models import FuelStation


@functools.cache
def station_index() -> StationIndex:
    """Load all stations into memory once per process, so requests never query them.

    Loaded lazily rather than in AppConfig.ready(), where Django advises against
    database access (and where migrate would run before the table exists).
    Restart the process after re-importing stations.
    """
    fields = ("id", "name", "address", "city", "state", "lat", "lon", "price")
    return StationIndex(
        Station(*row[:-1], price=float(row[-1]))
        for row in FuelStation.objects.values_list(*fields).iterator()
    )
