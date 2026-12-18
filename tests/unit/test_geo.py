import json
from pathlib import Path

import pytest

from planner.geo import haversine_miles, point_segment, thin

FIXTURE = Path(__file__).parents[1] / "fixtures" / "osrm_dallas_chicago.json"


def test_haversine_known_distance():
    # Dallas to Chicago great-circle distance is about 803 miles.
    assert haversine_miles((32.7767, -96.7970), (41.8781, -87.6298)) == pytest.approx(803, abs=2)


def test_point_segment_perpendicular_and_endpoints():
    a, b = (40.0, -100.0), (40.0, -99.0)  # east-west segment
    dist, t = point_segment((40.1, -99.5), a, b)
    assert dist == pytest.approx(6.9, abs=0.1)  # 0.1 degree of latitude
    assert t == pytest.approx(0.5, abs=0.01)
    assert point_segment((40.0, -101.0), a, b)[1] == 0.0  # before the start clamps to a
    assert point_segment(a, a, a) == (0.0, 0.0)  # zero-length segment


def test_thin_keeps_ends_and_measures_full_length():
    points = [(40.0, -100.0 + i * 0.001) for i in range(1001)]  # about 53 miles east
    kept, markers = thin(points, 0.5)
    assert kept[0] == points[0] and kept[-1] == points[-1]
    assert markers[-1] == pytest.approx(haversine_miles(points[0], points[-1]), rel=1e-3)
    assert all(0.5 <= b - a < 0.6 for a, b in zip(markers[:-2], markers[1:-1], strict=True))


def test_thinned_real_route_stays_within_spacing_of_the_road():
    coords = json.loads(FIXTURE.read_text())["routes"][0]["geometry"]["coordinates"]
    points = [(lat, lon) for lon, lat in coords]
    kept, markers = thin(points, 0.5)
    assert len(kept) < len(points) / 5
    assert markers[-1] == pytest.approx(963.2, rel=0.002)  # OSRM's road distance
    segments = list(zip(kept, kept[1:], strict=False))
    for p in points[::50]:
        assert min(point_segment(p, a, b)[0] for a, b in segments) <= 0.5
