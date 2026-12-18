import pytest
import requests
import responses

from routing.geocode import NOMINATIM_URL, GeocodingUnavailable, LocationError, resolve
from stations.models import City


@pytest.fixture
def cities(db):
    for name, key, state, lat, lon in [
        ("St. Louis", "SAINTLOUIS", "MO", 38.6, -90.2),
        ("Anchorage", "ANCHORAGE", "AK", 61.2, -149.9),
    ]:
        City.objects.create(name=name, key=key, state=state, lat=lat, lon=lon, source="gazetteer")


@responses.activate  # no network allowed
def test_city_found_offline_despite_spelling(cities):
    assert resolve("st louis, mo") == (38.6, -90.2, False)


def test_coordinates_pass_through():
    assert resolve({"lat": 32.78, "lon": -96.8}) == (32.78, -96.8, False)


@pytest.mark.parametrize("bad", ["Dallas", "Dallas, Texas", ", TX", "Dallas, T1"])
def test_malformed_city_rejected(bad, db):
    with pytest.raises(LocationError, match="City, ST"):
        resolve(bad)


@pytest.mark.parametrize("outside", [{"lat": 21.3, "lon": -157.8}, {"lat": 51.5, "lon": -0.1}])
def test_coordinates_outside_contiguous_us_rejected(outside):
    with pytest.raises(LocationError, match="outside"):
        resolve(outside)


def test_known_city_outside_contiguous_us_rejected(cities):
    with pytest.raises(LocationError, match="outside"):
        resolve("Anchorage, AK")


@responses.activate
def test_unknown_city_without_user_agent_makes_no_call(cities, settings):
    settings.NOMINATIM_USER_AGENT = ""
    with pytest.raises(LocationError, match="Unknown city"):
        resolve("Nowhere, TX")


@responses.activate
def test_unknown_city_falls_back_to_nominatim(cities, settings):
    settings.NOMINATIM_USER_AGENT = "test-agent/1"
    place = {
        "lat": "30.1",
        "lon": "-97.1",
        "category": "place",
        "address": {"ISO3166-2-lvl4": "US-TX"},
    }
    responses.get(NOMINATIM_URL, json=[place])
    assert resolve("Smallville, TX") == (30.1, -97.1, True)


@responses.activate
def test_nominatim_outage_is_not_a_bad_input(cities, settings):
    settings.NOMINATIM_USER_AGENT = "test-agent/1"
    responses.get(NOMINATIM_URL, body=requests.ConnectionError())
    with pytest.raises(GeocodingUnavailable):
        resolve("Smallville, TX")
