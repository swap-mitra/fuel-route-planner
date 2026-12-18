from decimal import Decimal

import pytest

from stations.index import station_index
from stations.models import FuelStation


@pytest.mark.django_db
def test_loads_stations_from_database_with_float_price():
    FuelStation.objects.create(
        id=7,
        name="WOODSHED",
        address="I-44, EXIT 283",
        city="Big Cabin",
        state="OK",
        rack_id=307,
        price=Decimal("3.00733333"),
        lat=36.5,
        lon=-95.2,
    )
    station_index.cache_clear()
    try:
        [s] = station_index().in_bbox(36, -96, 37, -95)
    finally:
        station_index.cache_clear()
    assert (s.id, s.name, s.state, s.price) == (7, "WOODSHED", "OK", 3.00733333)
