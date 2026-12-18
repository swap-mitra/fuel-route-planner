from planner.index import StationIndex
from planner.types import Station


def station(id, lat, lon):
    return Station(id, f"S{id}", "", "", "TX", lat, lon, 3.0)


def ids(stations):
    return sorted(s.id for s in stations)


def test_bbox_returns_only_stations_inside():
    index = StationIndex(
        [station(1, 32.8, -96.8), station(2, 32.9, -96.6), station(3, 41.9, -87.6)]
    )
    assert ids(index.in_bbox(32.7, -96.9, 32.85, -96.7)) == [1]
    assert ids(index.in_bbox(32.0, -97.0, 33.0, -96.0)) == [1, 2]


def test_bbox_spanning_many_cells_and_negative_longitudes():
    stations = [station(i, 30 + i * 0.3, -100 + i * 0.3) for i in range(20)]
    index = StationIndex(stations)
    assert len(index) == 20
    assert ids(index.in_bbox(31.0, -99.0, 32.9, -97.1)) == [4, 5, 6, 7, 8, 9]


def test_edges_are_inclusive_including_cell_boundaries():
    index = StationIndex([station(1, 32.25, -96.5), station(2, 32.0, -96.0)])
    assert ids(index.in_bbox(32.25, -96.5, 32.25, -96.5)) == [1]
    assert ids(index.in_bbox(31.0, -97.0, 32.0, -96.0)) == [2]
