"""Import the fuel price CSV into FuelStation, geocoded to city centroids."""

import csv
import json
import time
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from routing.geocode import nominatim_lookup
from stations.models import City, FuelStation
from stations.normalize import city_key

PRICES_CSV = Path(settings.BASE_DIR) / "fuel-prices-for-be-assessment.csv"
# Nominatim answers for cities the gazetteer lacks, committed so setup never calls out.
# Keys are "CITYKEY|ST"; null means Nominatim found nothing in that state.
NOMINATIM_CACHE = Path(__file__).resolve().parents[2] / "data" / "nominatim_cities.json"

US_STATES = frozenset(
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV "
    "NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY".split()
)


@dataclass
class PriceRows:
    stations: dict[int, dict]  # OPIS ID -> the row with that station's lowest price
    rows: int
    non_us_rows: int


def read_prices(path: Path) -> PriceRows:
    """Read the CSV, drop non-US rows, and keep the cheapest row per station ID.

    Duplicate IDs are the same site listed under several brands or racks, and a driver
    pays the lowest posted price.
    """
    stations: dict[int, dict] = {}
    rows = non_us = 0
    with path.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            rows += 1
            state = row["State"].strip()
            if state not in US_STATES:
                non_us += 1
                continue
            station = {
                "id": int(row["OPIS Truckstop ID"]),
                "name": row["Truckstop Name"].strip(),
                "address": row["Address"].strip(),
                "city": row["City"].strip(),
                "state": state,
                "rack_id": int(row["Rack ID"]),
                "price": Decimal(row["Retail Price"]),
            }
            current = stations.get(station["id"])
            if current is None or station["price"] < current["price"]:
                stations[station["id"]] = station
    return PriceRows(stations=stations, rows=rows, non_us_rows=non_us)


def geocode(
    stations: list[dict], centroids: dict[tuple[str, str], tuple[float, float]]
) -> tuple[list[FuelStation], set[tuple[str, str]]]:
    """Place each station at its city's centroid.

    Returns the located stations and the (city, state) pairs that had no match.
    """
    located, unmatched = [], set()
    for s in stations:
        point = centroids.get((city_key(s["city"]), s["state"]))
        if point is None:
            unmatched.add((s["city"], s["state"]))
            continue
        located.append(FuelStation(**s, lat=point[0], lon=point[1]))
    return located, unmatched


def fill_cache(cache: dict, missing: list[tuple[str, str]], user_agent: str, write) -> None:
    """Ask Nominatim for each missing (city, state), at its policy limit of 1 request/s."""
    for i, (city, state) in enumerate(missing):
        if i:
            time.sleep(1)
        point = nominatim_lookup(city, state, user_agent)
        cache[f"{city_key(city)}|{state}"] = point
        write(f"  nominatim {i + 1}/{len(missing)}: {city}, {state} -> {point}")


class Command(BaseCommand):
    help = (
        "Import fuel prices into FuelStation (replaces all stations). Run load_cities first. "
        "Cities missing from the gazetteer come from the committed Nominatim cache."
    )

    def add_arguments(self, parser):
        parser.add_argument("--path", type=Path, default=PRICES_CSV)
        parser.add_argument("--cache", type=Path, default=NOMINATIM_CACHE)
        parser.add_argument(
            "--nominatim",
            action="store_true",
            help="Query Nominatim for unmatched cities not yet in the cache, and save them.",
        )

    def handle(self, *args, path: Path, cache: Path, nominatim: bool, **options):
        prices = read_prices(path)
        centroids = {
            (key, state): (lat, lon)
            for key, state, lat, lon in City.objects.filter(
                source=City.Source.GAZETTEER
            ).values_list("key", "state", "lat", "lon")
        }
        _, unmatched = geocode(list(prices.stations.values()), centroids)

        cached = json.loads(cache.read_text()) if cache.exists() else {}
        missing = sorted(p for p in unmatched if f"{city_key(p[0])}|{p[1]}" not in cached)
        if missing and nominatim:
            if not settings.NOMINATIM_USER_AGENT:
                raise CommandError("Set NOMINATIM_USER_AGENT to use --nominatim.")
            try:
                fill_cache(cached, missing, settings.NOMINATIM_USER_AGENT, self.stdout.write)
            finally:
                # Keep what was fetched even if a later request fails.
                cache.write_text(json.dumps(cached, indent=1, sort_keys=True) + "\n")

        names = {f"{city_key(c)}|{s}": c for c, s in unmatched}
        nominatim_cities = [
            City(
                name=names[k],
                key=k.split("|")[0],
                state=k.split("|")[1],
                lat=point[0],
                lon=point[1],
                source=City.Source.NOMINATIM,
            )
            for k, point in cached.items()
            if point is not None and k in names
        ]
        centroids.update({(c.key, c.state): (c.lat, c.lon) for c in nominatim_cities})
        located, unmatched = geocode(list(prices.stations.values()), centroids)
        with transaction.atomic():
            City.objects.filter(source=City.Source.NOMINATIM).delete()
            City.objects.bulk_create(nominatim_cities)
            FuelStation.objects.all().delete()
            FuelStation.objects.bulk_create(located)

        excluded = len(prices.stations) - len(located)
        self.stdout.write(
            f"Rows read: {prices.rows}\n"
            f"Non-US rows dropped: {prices.non_us_rows}\n"
            f"Unique US stations: {len(prices.stations)}\n"
            f"Cities placed by Nominatim cache: {len(nominatim_cities)}\n"
            f"Stations loaded: {len(located)}\n"
            f"Stations excluded, city not found: {excluded} "
            f"({len(unmatched)} cities)"
        )
        if missing and not nominatim:
            self.stdout.write(f"{len(missing)} cities not in the cache; rerun with --nominatim.")
        for city, state in sorted(unmatched, key=lambda c: (c[1], c[0])):
            self.stdout.write(f"  unmatched: {city}, {state}")
