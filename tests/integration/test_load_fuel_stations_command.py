import json

import pytest
import responses
from django.core.management import call_command

from stations.models import City, FuelStation

HEADER = "OPIS Truckstop ID,Truckstop Name,Address,City,State,Rack ID,Retail Price\n"


@pytest.fixture
def inputs(tmp_path):
    csv_path = tmp_path / "prices.csv"
    csv_path.write_text(
        HEADER
        + "1,A,X,Dallas,TX,1,3.1\n"
        + "2,B,X,Eastaboga,AL,1,3.2\n"
        + "3,C,X,Nowhere,AL,1,3.3\n",
        encoding="utf-8",
    )
    cache_path = tmp_path / "cache.json"
    cache_path.write_text(json.dumps({"EASTABOGA|AL": [33.6, -86.0], "NOWHERE|AL": None}))
    City.objects.create(
        name="Dallas", key="DALLAS", state="TX", lat=32.8, lon=-96.8, source="gazetteer"
    )
    return ["--path", str(csv_path), "--cache", str(cache_path)]


@pytest.mark.django_db
@responses.activate  # any real HTTP call fails the test
def test_uses_cache_offline_and_excludes_unfound(inputs):
    call_command("load_fuel_stations", *inputs)
    assert dict(FuelStation.objects.values_list("id", "lat")) == {1: 32.8, 2: 33.6}
    nominatim = City.objects.get(source="nominatim")
    assert (nominatim.name, nominatim.key, nominatim.state) == ("Eastaboga", "EASTABOGA", "AL")


@pytest.mark.django_db
def test_rerun_replaces_rows(inputs):
    call_command("load_fuel_stations", *inputs)
    call_command("load_fuel_stations", *inputs)
    assert FuelStation.objects.count() == 2
    assert City.objects.filter(source="nominatim").count() == 1
