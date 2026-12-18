from decimal import Decimal

from stations.management.commands.load_fuel_stations import geocode, read_prices

HEADER = "OPIS Truckstop ID,Truckstop Name,Address,City,State,Rack ID,Retail Price\n"


def write_csv(tmp_path, rows):
    path = tmp_path / "prices.csv"
    path.write_text(HEADER + "".join(f"{r}\n" for r in rows), encoding="utf-8")
    return path


def test_drops_canadian_rows(tmp_path):
    prices = read_prices(
        write_csv(
            tmp_path,
            ["1,A,X,Big Cabin,OK,1,3.0", "2,B,X,Calgary,AB,1,3.0", "3,C,X,Toronto,ON,1,3.0"],
        )
    )
    assert list(prices.stations) == [1]
    assert (prices.rows, prices.non_us_rows) == (3, 2)


def test_duplicate_ids_keep_lowest_price_row(tmp_path):
    prices = read_prices(
        write_csv(
            tmp_path,
            [
                "20,PILOT TRAVEL CENTER,X,Gila Bend,AZ,1,3.899",
                "20,PILOT,X,Gila Bend,AZ,2,3.75733333",
                "20,FLYING J,X,Gila Bend,AZ,3,3.95",
            ],
        )
    )
    station = prices.stations[20]
    assert station["price"] == Decimal("3.75733333")
    assert (station["name"], station["rack_id"]) == ("PILOT", 2)


def test_strips_whitespace_and_quoted_commas(tmp_path):
    prices = read_prices(write_csv(tmp_path, ['7,WOODSHED ,"I-44, EXIT 283",Big Cabin  ,OK,1,3']))
    station = prices.stations[7]
    assert (station["name"], station["address"], station["city"]) == (
        "WOODSHED",
        "I-44, EXIT 283",
        "Big Cabin",
    )


def test_geocode_uses_normalised_city_and_reports_unmatched():
    stations = [
        {"id": 1, "city": "St. Louis", "state": "MO"},
        {"id": 2, "city": "Nowhere", "state": "MO"},
        {"id": 3, "city": "St Louis", "state": "IL"},  # same name, wrong state
    ]
    located, unmatched = geocode(stations, {("SAINTLOUIS", "MO"): (38.6, -90.2)})
    assert [(s.id, s.lat, s.lon) for s in located] == [(1, 38.6, -90.2)]
    assert unmatched == {("Nowhere", "MO"), ("St Louis", "IL")}
