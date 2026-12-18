# Architecture: Fuel Route Planner API

This document describes how the system is built. The SDD (`SDD.md`) covers requirements, the algorithm and design decisions.

## 1. System context

```mermaid
flowchart LR
    Client[Postman / Browser] -->|POST /api/v1/route-plan/| API[Django API]
    Client -->|GET /api/v1/route-plan/map/| API
    API -->|1 call per uncached route| OSRM[(OSRM public routing API)]
    API -.->|rare fallback only| NOM[(Nominatim geocoder)]
    Browser[Browser map page] -->|tiles| OSM[(OpenStreetMap tiles)]
    subgraph Offline, one time
        CSV[fuel-prices CSV] --> Import[load_fuel_stations command]
        GAZ[US Census Gazetteer] --> Import
        NC[Committed Nominatim cache] --> Import
        Import --> DB[(SQLite)]
    end
    DB -->|loaded at startup| API
```

## 2. Request flow

```mermaid
sequenceDiagram
    participant C as Client
    participant V as RoutePlanView
    participant G as Geocoder
    participant K as Cache
    participant R as OSRM client
    participant M as Corridor matcher
    participant O as Optimiser

    C->>V: POST {start, finish}
    V->>G: resolve(start), resolve(finish)
    G-->>V: coordinates (offline gazetteer)
    V->>K: get(route key)
    alt cache hit
        K-->>V: thinned route + corridor stations
    else cache miss
        V->>R: GET /route (1 call)
        R-->>V: geometry, distance
        V->>M: thin route, match stations
        M-->>V: stations with mile markers
        V->>K: set(route key, route + stations)
    end
    V->>O: plan stops (500 mi, 10 mpg, $5 per stop)
    O-->>V: stops, gallons, cost
    V-->>C: 200 JSON (stops, totals, GeoJSON, map_url)
```

## 3. Project layout

```text
.                               # repo root
├── config/                     # Django project
│   ├── settings.py             # OSRM_BASE_URL and NOMINATIM_USER_AGENT from env; planner constants
│   └── urls.py
├── stations/                   # data app
│   ├── models.py               # City, FuelStation
│   ├── management/commands/
│   │   ├── load_cities.py          # Census gazetteer into City
│   │   └── load_fuel_stations.py   # CSV import, US filter, dedupe, geocode
│   ├── data/                   # committed gazetteer zip and Nominatim cache
│   ├── normalize.py            # city name keys shared by import and request geocoding
│   └── index.py                # station_index(): lazy, process-wide StationIndex
├── planner/                    # domain logic, no Django imports
│   ├── geo.py                  # haversine, thin (with mile markers), point-to-segment distance
│   ├── index.py                # StationIndex (lat/lon grid)
│   ├── corridor.py             # match stations to route via a grid of route vertices
│   ├── optimizer.py            # exact fuel-stop planner with a per-stop cost
│   └── types.py                # dataclasses: Station, Route, Stop, Plan
├── routing/
│   ├── osrm.py                 # single-call OSRM client, timeout, retry
│   └── geocode.py              # resolve(): City table, Nominatim fallback, US bounds check
├── api/
│   ├── serializers.py          # input validation
│   ├── views.py                # RoutePlanView, route_map, HealthView
│   ├── services.py             # orchestrates geocode → route → match → plan, response shape, caching
│   └── templates/api/map.html  # Leaflet map
├── tests/
│   ├── unit/                   # optimiser, corridor, importer, geo
│   ├── integration/            # endpoint with mocked OSRM, coast-to-coast performance
│   └── fixtures/               # recorded OSRM: Dallas to Chicago, LA to New York (gzipped)
├── postman/collection.json
├── Dockerfile
├── docker-compose.yml
├── Makefile
└── README.md
```

## 4. Components

| Component | Responsibility | Key points |
|---|---|---|
| `load_cities` | One-time import | Loads ~32k Census place centroids into `City`. Strips legal suffixes ("city", "CDP"); an incorporated place wins over a CDP of the same name. |
| `load_fuel_stations` | One-time import | Keeps US states only, keeps lowest price per OPIS ID, normalises city names, geocodes via gazetteer, then the committed Nominatim cache. `--nominatim` fills cache misses at 1 req/s. Prints counts and unmatched cities. |
| `StationIndex` | In-memory spatial index of ~6.6k stations | Loaded by `stations.index.station_index()` (about 60 ms), called from `config/wsgi.py` at startup, since Django advises against DB access in `AppConfig.ready()`. Grid of 0.25° cells. Lookup by bounding box in O(cells). |
| `geocode.resolve()` | Turn input into coordinates | `"City, ST"` hits the `City` table. Coordinates are validated against a USA bounding box. Nominatim only if the city is missing. |
| `osrm.get_route()` | The only per-request external call | `overview=full&geometries=geojson`, `requests.Session`, 10 s timeout, one retry. |
| `corridor.match()` | Find stations near the route | Takes the thinned route, builds a grid of route vertices, computes point-to-segment distance next to each station's nearest vertex, keeps stations within `CORRIDOR_MILES`. |
| `optimizer.plan()` | Choose stops and quantities | Exact search over (station, arrival fuel) minimising fuel spend plus `FUEL_STOP_COST` per stop. Pure function, checked against exhaustive search. |
| `services.plan_route()` | Orchestration and caching | Caches the thinned route and corridor stations on rounded coordinates; the optimiser always reruns. Records `routing_calls`, `cache_hit`, `routing_ms` and `compute_ms` in `meta`. |
| `RoutePlanView` | HTTP layer | DRF `APIView`, serializer validation, maps domain errors: `LocationError` 400; `InfeasibleRoute`, `RouteNotFound` 422; `RoutingError`, `GeocodingUnavailable` 502. |
| `route_map` | HTML map | Renders `api/map.html` with the plan passed through `json_script`. Reuses the cache, so no extra routing call. |
| `HealthView` | Readiness | Stations loaded, or 503 if none. |

## 5. Layering rules

```mermaid
flowchart TB
    api[api: views, serializers] --> services[api.services]
    services --> routing[routing: osrm, geocode]
    services --> planner[planner: pure domain logic]
    services --> stations[stations: models, index]
    planner -.->|no imports from| api
```

- `planner/` holds pure Python with no Django or network imports. This keeps the core algorithm fast to test and easy to explain in the Loom.
- Only `routing/` talks to external services.
- Only `services.py` knows about caching.

## 6. Data flow at import time

```mermaid
flowchart LR
    A[Read CSV 8,151 rows] --> B[Keep US states 7,531 rows]
    B --> C[Collapse duplicate IDs to min price 6,626 stations]
    C --> D[Normalise city names]
    D --> E{In Census Gazetteer?}
    E -->|yes| F[City centroid lat/lon]
    E -->|no| G[Committed Nominatim cache, filled at 1 req/s with --nominatim]
    G -->|found| F
    G -->|not found| H[Excluded, listed in importer output: 6 stations]
    F --> I[(FuelStation table: 6,620 stations)]
```

## 7. Configuration

| Setting | Default | Purpose |
|---|---|---|
| `OSRM_BASE_URL` (env) | `https://router.project-osrm.org` | Swap to a self-hosted OSRM. |
| `VEHICLE_RANGE_MILES` | `500` | Max distance per tank. |
| `VEHICLE_MPG` | `10` | Fuel economy. |
| `CORRIDOR_MILES` | `5` | Max distance from route for a station to count. |
| `FUEL_STOP_COST` | `5.0` | Planning cost per stop in USD; not added to reported fuel cost. |
| `ROUTE_SPACING_MILES` | `0.5` | Spacing of kept route points; also the max distance of the thinned line from the road. |
| `CACHES` | locmem, 24 h, 1,000 entries | Route and corridor cache. Point at Redis for multi-process deployments. |
| `NOMINATIM_USER_AGENT` (env) | empty: fallback off | Nominatim usage policy. Needed by `load_fuel_stations --nominatim` and for request-time fallback. |

## 8. Performance budget (coast-to-coast request, cold)

| Step | Budget |
|---|---|
| Input validation and geocoding (offline) | < 5 ms |
| OSRM call | 300 to 1,000 ms (external; measured 0.7 to 3.7 s on the public demo) |
| Polyline thinning and mile markers | < 30 ms (measured about 11 ms) |
| Corridor matching | < 50 ms (measured about 19 ms) |
| Optimisation | < 15 ms (measured 3 to 11 ms) |
| Serialisation | < 20 ms |
| **Server compute total** | **< 150 ms** |
| Cached repeat request | < 50 ms total |

## 9. Deployment

- **Local:** `make setup` (`uv sync`, migrate, `load_cities`, `load_fuel_stations`) then `make run`.
- **Docker:** `docker compose up --build` runs Gunicorn as one process with 8 threads, so all requests share the in-memory cache. The station import runs at image build. A secret key is generated per start unless `DJANGO_SECRET_KEY` is set.
- Stations are imported from committed data (CSV, gazetteer zip, Nominatim cache) in about 5 seconds with no network calls.

## 10. Observability

- `meta` block in every response exposes `routing_calls`, `cache_hit` and `compute_ms`, which also makes the call budget easy to show in the Loom.
- `/health/` reports stations loaded, and 503 when there are none.

## 11. Known limitations and next steps

| Limitation | Next step |
|---|---|
| Stations geocoded to city centroid | Geocode highway exits with a paid geocoder or OSM exit nodes. |
| Detour miles not costed | Add detour cost to each candidate's effective price. |
| Public OSRM has no SLA | Self-host OSRM with a US extract. |
| Static prices from CSV | Scheduled import from a live price feed. |
| Single-process locmem cache | Redis for shared cache across workers. |
