# Fuel Route Planner API

A Django API that takes a start and finish in the USA and returns the driving route, the cheapest places to fuel up along it, and the total fuel cost. The vehicle has a 500-mile range and does 10 miles per gallon. Prices come from the provided `fuel-prices-for-be-assessment.csv`.

![Miami to Seattle: 8 fuel stops on the route map](docs/map.png)

- **One routing call per new route, none for a repeat.** OSRM is the only per-request external call; routes are cached.
- **About 15 to 60 ms of server compute** for a plan, coast to coast included (the OSRM call itself takes 0.3 to 3.7 s on the public demo server). A cached request takes about 20 to 35 ms end to end.
- **Provably cheapest plan** under a stated cost model, checked against exhaustive search in the tests.

## Quick start

With Docker (one command; the image imports the stations at build time):

```sh
docker compose up --build
```

Or locally with [uv](https://docs.astral.sh/uv/) (Python 3.12):

```sh
make setup   # uv sync, migrate, load_cities, load_fuel_stations (offline, a few seconds)
make run     # http://127.0.0.1:8000
```

Without `make` (for example on Windows), run the same steps:

```sh
uv sync
uv run python manage.py migrate
uv run python manage.py load_cities
uv run python manage.py load_fuel_stations
uv run python manage.py runserver 8000
```

Then try it:

```sh
curl -X POST http://127.0.0.1:8000/api/v1/route-plan/ \
  -H "Content-Type: application/json" \
  -d '{"start": "Dallas, TX", "finish": "Chicago, IL"}'
```

Open the `map_url` from the response in a browser to see the map. A Postman collection with every demo request is in [`postman/collection.json`](postman/collection.json); set `baseUrl` if the API is not on `http://localhost:8000`.

## API

### `POST /api/v1/route-plan/`

| Field | Type | Notes |
|---|---|---|
| `start`, `finish` | `"City, ST"`, `"lat,lon"` or `{"lat": .., "lon": ..}` | Must be in the contiguous USA. |
| `start_fuel_level` | number 0 to 1, optional | Starting tank as a fraction of full. Default `1.0`. |

Response (Dallas to Chicago, route coordinates trimmed):

```json
{
  "start": {"query": "Dallas, TX", "lat": 32.793333, "lon": -96.766513},
  "finish": {"query": "Chicago, IL", "lat": 41.837045, "lon": -87.684939},
  "vehicle": {"range_miles": 500, "mpg": 10, "tank_gallons": 50.0, "start_fuel_level": 1.0},
  "planning": {"corridor_miles": 5, "stop_cost_usd": 5.0},
  "total_distance_miles": 963.2,
  "total_gallons": 96.32,
  "total_fuel_cost": 133.86,
  "fuel_stops": [
    {
      "station_id": 68256,
      "name": "EXTRA MILE TRUCK STOP",
      "address": "I-30 EXIT 208",
      "city": "Hooks",
      "state": "TX",
      "lat": 33.470695,
      "lon": -94.286542,
      "mile_marker": 163.2,
      "detour_miles": 0.3,
      "price_per_gallon": 2.817,
      "gallons_purchased": 16.32,
      "cost": 45.99
    },
    {
      "station_id": 69861,
      "name": "HUCKS FOOD & FUEL #379",
      "address": "I-57, EXIT 53",
      "city": "Marion",
      "state": "IL",
      "lat": 37.734445,
      "lon": -88.941164,
      "mile_marker": 649.9,
      "detour_miles": 1.0,
      "price_per_gallon": 2.929,
      "gallons_purchased": 30.0,
      "cost": 87.87
    }
  ],
  "route": {"type": "Feature", "properties": {}, "geometry": {"type": "LineString", "coordinates": [[-96.76642, 32.79325], "..."]}},
  "meta": {"routing_calls": 1, "cache_hit": false, "geocoding_calls": 0, "stations_in_corridor": 164, "routing_ms": 1061, "compute_ms": 58},
  "map_url": "/api/v1/route-plan/map/?start=Dallas%2C+TX&finish=Chicago%2C+IL&start_fuel_level=1.0"
}
```

| Status | When |
|---|---|
| 400 | Malformed input, unknown city, or a location outside the contiguous USA. |
| 422 | No road route, or a stretch longer than a full tank with no station (`gap_from_mile`, `gap_to_mile`). |
| 502 | OSRM (or Nominatim, when enabled) failed or timed out. |

### `GET /api/v1/route-plan/map/?start=..&finish=..`

The same plan as a Leaflet map with numbered stops. It shares the route cache, so following `map_url` costs no routing call.

### `GET /health/`

`{"status": "ok", "stations_loaded": 6620}`, or 503 if the stations were never imported.

## How it works

```
"City, ST" ──► City table (offline) ──► OSRM, 1 call (cached) ──► thin route ──► corridor match ──► optimiser
```

**Station data (one-time import, offline).** The CSV has no coordinates and its addresses are highway exits, which geocode poorly. Stations are placed at their city's centroid instead:

- 8,151 rows, of which 620 are Canadian and dropped. Duplicate station IDs (the same site under several brands or racks) keep their lowest price: 6,626 US stations.
- Cities are matched against the US Census Gazetteer of 32k places (committed), after name normalisation (`St.`/`Saint`, `Mc Lean`/`McLean`, accents).
- The 237 cities the gazetteer lacks (townships, hamlets) were looked up once on Nominatim. The answers are committed, so setup and requests never call it. A Nominatim answer counts only if it is a place in the right state; fuzzy matches otherwise land in another state ("MI" read as Mississippi) or on a business. 6 stations stay excluded rather than misplaced: **6,620 stations loaded**.

**Per request.**

1. **Geocode** `"City, ST"` from the same City table. No network call.
2. **Route**: one OSRM call (`overview=full`, GeoJSON), 10 s timeout, one retry. Cached on rounded coordinates.
3. **Thin** the route in one pass, keeping a point every 0.5 road miles (34.5k points become 4.5k coast to coast, in about 11 ms), with mile markers. Douglas-Peucker took about 160 ms on the same route, and OSRM's own simplified overview strays over 5 miles from the road.
4. **Corridor match**: stations within 5 miles of the route, found through grids of stations and route points rather than a stations-by-segments scan (about 19 ms coast to coast).
5. **Optimise**: an exact search for the cheapest plan (below), 3 to 11 ms.

**The optimiser.** It minimises fuel spend plus **$5 per stop**, which stands in for the driver's time. Pure cheapest fuel has a neat greedy solution, but it produced plans like Miami to Seattle with 20 stops, some buying under a gallon to save cents. With the stop cost that trip takes 8 stops for $3.71 more fuel. The stop cost shapes the plan only: `total_fuel_cost` is fuel money.

With a stop cost the greedy is no longer optimal, so the planner searches exactly. It uses a known property of this problem (Khuller, Malekian and Mestre, *To fill or not to fill*, 2007): some optimal plan buys, at every stop, either a full tank or just enough to reach its next stop. So a station is only reached with a few possible fuel levels, and a dynamic programme over (station, arrival fuel) with dominated levels pruned stays small. A unit test compares it against brute force on 600 random routes with stop costs from $0 to $10.

## Assumptions

- The truck leaves with a full tank (adjustable with `start_fuel_level`), and fuel cannot be bought at the start point itself. `total_fuel_cost` counts fuel bought on the way; `total_gallons` is the fuel burned for the whole trip.
- A station counts if its city centroid is within 5 miles of the route. Detour miles are reported per stop but not costed.
- Duplicate station rows keep the lowest price (the CSV has no timestamps to pick the latest).
- Routing is limited to the contiguous USA.

## Known limitations and next steps

| Limitation | Next step |
|---|---|
| Stations sit at city centroids, so a stop can be a few miles off. | Geocode highway exits from OSM exit nodes or a paid geocoder. |
| Public OSRM demo: no SLA, 0.3 to 3.7 s per call. | Self-host OSRM with a US extract (`OSRM_BASE_URL`). |
| In-process cache: lost on restart, not shared between processes. | Point `CACHES` at Redis. |
| Detour distance is not costed. | Add each station's detour fuel to its effective price. |
| Static prices from the CSV. | Scheduled import from a live price feed. |

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `OSRM_BASE_URL` | `https://router.project-osrm.org` | Routing server. |
| `NOMINATIM_USER_AGENT` | empty (fallback off) | Enables Nominatim for cities missing from the City table, at import (`load_fuel_stations --nominatim`) and at request time. |
| `DJANGO_SECRET_KEY` | dev key | Required when `DJANGO_DEBUG=0`. The Docker image generates one per start. |
| `DJANGO_DEBUG` | `1` | `0` in Docker. |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1` | Comma-separated. |

Planner constants (range, mpg, corridor width, stop cost) are in `config/settings.py`.

## Tests

```sh
make test    # or: uv run pytest
make lint    # ruff
```

80 tests in about 4 seconds, with OSRM mocked from recorded responses:

- **Unit:** optimiser (including the brute-force check), corridor matching, geometry, city name normalisation, the importers, the OSRM and Nominatim clients.
- **Integration:** the endpoint end to end (one routing call, cache hits, every error status, the map page, health).
- **Performance:** Los Angeles to New York on the real 6,620 stations must compute in under 150 ms, and a cached request must finish in under 50 ms.

## Layout

```
config/     settings, URLs, WSGI (loads the station index at startup)
stations/   models, importers (management/commands), committed source data (data/)
planner/    pure Python: geometry, station grid, corridor matching, optimiser
routing/    the external calls: OSRM client, geocoding
api/        serializer, service (orchestration and caching), views, map template
tests/      unit/, integration/, fixtures/ (recorded OSRM routes)
postman/    demo collection
```

`SDD.md` and `ARCHITECTURE.md` hold the design and the reasoning behind it.

## Data sources

- Fuel prices: `fuel-prices-for-be-assessment.csv`, provided with the assessment.
- City centroids: [US Census Bureau 2025 Gazetteer](https://www.census.gov/geographies/reference-files/time-series/geo/gazetteer-files.html), public domain.
- Gap-filling city locations and map tiles: © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors, ODbL; looked up through Nominatim.
- Routing: [OSRM](https://project-osrm.org/) public demo server.
