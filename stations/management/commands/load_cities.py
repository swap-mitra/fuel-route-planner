"""Load US place centroids from the Census Gazetteer into the City table."""

import csv
import io
import zipfile
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import transaction

from stations.models import City
from stations.normalize import city_key, gazetteer_place_name

GAZETTEER_ZIP = Path(__file__).resolve().parents[2] / "data" / "2025_Gaz_place_national.zip"


def read_gazetteer(path: Path) -> list[City]:
    """Parse the zipped, pipe-delimited Census places file into unsaved City rows.

    Several places can share a name in one state. An incorporated place wins over a
    census-designated place (CDP), since truck stops are listed under the town name.
    """
    cities: dict[tuple[str, str], tuple[bool, City]] = {}
    with zipfile.ZipFile(path) as archive:
        with archive.open(archive.namelist()[0]) as raw:
            for row in csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8"), delimiter="|"):
                name = gazetteer_place_name(row["NAME"])
                ident = (city_key(name), row["USPS"])
                is_cdp = row["NAME"].endswith(" CDP")
                if ident in cities and (is_cdp or not cities[ident][0]):
                    continue
                cities[ident] = (
                    is_cdp,
                    City(
                        name=name,
                        key=ident[0],
                        state=ident[1],
                        lat=float(row["INTPTLAT"]),
                        lon=float(row["INTPTLONG"].strip()),
                        source=City.Source.GAZETTEER,
                    ),
                )
    return [city for _, city in cities.values()]


class Command(BaseCommand):
    help = "Load US place centroids from the Census Gazetteer (replaces earlier gazetteer rows)."

    def add_arguments(self, parser):
        parser.add_argument("--path", type=Path, default=GAZETTEER_ZIP)

    def handle(self, *args, path: Path, **options):
        cities = read_gazetteer(path)
        with transaction.atomic():
            City.objects.filter(source=City.Source.GAZETTEER).delete()
            # A place found by Nominatim earlier keeps its row; the gazetteer skips it.
            taken = set(City.objects.values_list("key", "state"))
            City.objects.bulk_create(c for c in cities if (c.key, c.state) not in taken)
        self.stdout.write(f"Loaded {len(cities)} cities from {path.name}")
