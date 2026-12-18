import pytest

from stations.normalize import city_key, gazetteer_place_name


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("St. Louis", "SAINT LOUIS"),
        ("Ft Worth", "Fort Worth"),
        ("Mc Lean", "McLean"),
        ("Española", "ESPANOLA"),
        ("Winston-Salem", "WINSTON SALEM"),
    ],
)
def test_city_key_matches_spelling_variants(a, b):
    assert city_key(a) == city_key(b)


def test_city_key_keeps_distinct_cities_apart():
    assert city_key("Salem") != city_key("Winston-Salem")


@pytest.mark.parametrize(
    ("census", "place"),
    [
        ("Abbeville city", "Abbeville"),
        ("Abanda CDP", "Abanda"),
        ("Nashville-Davidson metropolitan government (balance)", "Nashville-Davidson"),
        ("Lake of the Woods city", "Lake of the Woods"),
    ],
)
def test_gazetteer_place_name_strips_legal_description(census, place):
    assert gazetteer_place_name(census) == place
