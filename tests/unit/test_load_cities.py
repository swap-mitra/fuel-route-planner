import zipfile

from stations.management.commands.load_cities import read_gazetteer

HEADER = "USPS|GEOID|NAME|INTPTLAT|INTPTLONG\n"


def write_gazetteer(tmp_path, rows):
    path = tmp_path / "places.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("places.txt", HEADER + "".join(f"{r}\n" for r in rows))
    return path


def test_reads_centroid_and_strips_suffix(tmp_path):
    path = write_gazetteer(tmp_path, ["AL|1|Abbeville city|31.565164|-85.259165          "])
    [city] = read_gazetteer(path)
    assert (city.name, city.key, city.state) == ("Abbeville", "ABBEVILLE", "AL")
    assert (city.lat, city.lon) == (31.565164, -85.259165)


def test_incorporated_place_wins_over_cdp_in_either_order(tmp_path):
    for rows in (
        ["TX|1|Springfield CDP|1.0|1.0", "TX|2|Springfield city|2.0|2.0"],
        ["TX|2|Springfield city|2.0|2.0", "TX|1|Springfield CDP|1.0|1.0"],
    ):
        [city] = read_gazetteer(write_gazetteer(tmp_path, rows))
        assert city.lat == 2.0


def test_same_name_in_different_states_kept(tmp_path):
    rows = ["TX|1|Paris city|1.0|1.0", "TN|2|Paris city|2.0|2.0"]
    assert {c.state for c in read_gazetteer(write_gazetteer(tmp_path, rows))} == {"TX", "TN"}
