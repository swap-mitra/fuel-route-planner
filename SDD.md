# Software Design Document: Fuel Route Planner API

| | |
|---|---|
| Project | Spotter Backend Django Engineer assessment |
| Author | Swapnil Mitra |
| Status | Draft v1 |
| Stack | Python 3.12, latest stable Django (pin the exact release at build time), Django REST Framework |

## 1. Purpose

Build an API that takes a start and a finish location in the USA and returns:

1. A map of the driving route.
2. The cost-optimal fuel stops along that route, given a 500-mile range.
3. The total fuel cost, assuming 10 miles per gallon.

It must respond quickly and call the external routing API as little as possible (one call is ideal).

## 2. Scope

**In scope**
- `POST` JSON API for route planning.
- HTML map view built from the same result.
- One-time import of the provided fuel price CSV into the database.
- Offline geocoding of stations and of user-supplied US cities.
- Tests, README and a Postman collection for the Loom demo.

**Out of scope**
- Live fuel prices, traffic, tolls, truck-specific routing restrictions.
- Authentication, user accounts, rate limiting beyond basic Django defaults.
- Routing outside the contiguous USA.

## 3. Requirements

### 3.1 Functional

| ID | Requirement |
|---|---|
| FR-1 | Accept `start` and `finish` as either a `"City, ST"` string or `{lat, lon}`. |
| FR-2 | Reject locations outside the USA with a clear 400 error. |
| FR-3 | Fetch one driving route (geometry and distance) from a free routing service. |
| FR-4 | Choose fuel stops so the vehicle never travels more than 500 miles between fills. |
| FR-5 | Minimise total fuel spend using prices from the provided CSV. |
| FR-6 | Return each stop with name, address, coordinates, mile marker, price, gallons bought and cost. |
| FR-7 | Return total distance, total gallons and total fuel cost. |
| FR-8 | Return the route as GeoJSON, and serve an HTML map (Leaflet) of route and stops. |
| FR-9 | Return 422 if no feasible plan exists (a gap of more than 500 miles with no station). |

### 3.2 Non-functional

| ID | Requirement | Target |
|---|---|---|
| NFR-1 | External routing calls per request | 1 (0 on cache hit) |
| NFR-2 | Server-side compute, excluding the routing call | < 150 ms p95 for a coast-to-coast trip |
| NFR-3 | End-to-end latency, cold | < 1.5 s p95 (dominated by the routing call) |
| NFR-4 | End-to-end latency, cached | < 50 ms p95 |
| NFR-5 | No external geocoding at request time for `"City, ST"` inputs | Required |
| NFR-6 | Reproducible setup | `make setup && make run` or two Docker commands |
| NFR-7 | Test coverage of core logic | > 90% on `planner/` |

## 4. Input data analysis

Findings from `fuel-prices-for-be-assessment.csv`:

| Fact | Value |
|---|---|
| Rows | 8,151 |
| Columns | `OPIS Truckstop ID, Truckstop Name, Address, City, State, Rack ID, Retail Price` |
| Unique station IDs | 6,738 |
| Station IDs with more than one price | 597 |
| State or province codes | 57, including 9 Canadian (AB, BC, MB, NB, NS, ON, QC, SK, YT) |
| US-only rows / unique US stations | 7,531 / 6,626 |
| Stations placed after geocoding | 6,620 (6,284 via gazetteer cities, 336 via Nominatim; 6 excluded) |
| Price precision | Up to 8 decimals (e.g. `3.00733333`) |
| Unique US city + state pairs | 3,813 |
| Price range | $2.687 to $6.399 per gallon |
| Coordinates | **None.** Addresses are highway exits (e.g. `I-44, EXIT 283 & US-69`). |

### 4.1 Data decisions

| Decision | Choice | Reason |
|---|---|---|
| Canadian rows | Dropped at import | Requirement is USA only. |
| Duplicate station IDs | Keep one row per ID, using the **lowest** retail price | Duplicates appear to be the same site under different brand names or racks; a driver would pay the cheaper posted price. Counts printed by the importer. |
| Station coordinates | Geocode at **city level** from the US Census Gazetteer (public domain, offline) | Highway-exit addresses geocode poorly; city centroids are accurate to a few miles, which is acceptable for a 500-mile range problem and keeps request time free of geocoding calls. |
| Unmatched cities | One-time fallback to Nominatim at import, results committed as `stations/data/nominatim_cities.json`. A result counts only if it is a place or boundary in the station's state. | Keeps setup and runtime offline. Fuzzy hits otherwise land in another state ("MI" read as Mississippi) or on a business named after the town. 6 stations stay excluded rather than misplaced. |
| Prices | Stored as `Decimal(12,8)` | Keeps the CSV's full precision; `Decimal(6,3)` would round it. |

## 5. External services

| Service | Use | Calls per request | Notes |
|---|---|---|---|
| OSRM public demo (`router.project-osrm.org`) | Driving route geometry and distance | 1 | Free, no key. `overview=full&geometries=geojson`. Timeout 10 s. |
| US Census Gazetteer (places file) | Geocode stations and `"City, ST"` inputs | 0 (offline) | Loaded at import into a `City` table. |
| Nominatim | Fallback geocoding for unmatched station cities, and free-text inputs not in the gazetteer | 0 at import time only, 1 at most at request time for unusual inputs | Respect 1 req/s policy and set a User-Agent. |
| OpenStreetMap tiles via Leaflet | Map rendering in the browser | 0 server-side | Tiles load in the client. |

**Call budget per request:** 1 (OSRM) in the normal path. 2 to 3 only if a free-text location is not in the gazetteer, which meets the "two or three is acceptable" rule.

## 6. API design

### 6.1 `POST /api/v1/route-plan/`

**Request**
```json
{
  "start": "Dallas, TX",
  "finish": "Chicago, IL",
  "start_fuel_level": 1.0
}
```
- `start`, `finish`: `"City, ST"` string, or `{"lat": 32.78, "lon": -96.80}`.
- `start_fuel_level` (optional, 0.0 to 1.0, default `1.0`): fraction of a full tank at departure. See section 7.4.

**Response 200**
```json
{
  "start": {"query": "Dallas, TX", "lat": 32.7767, "lon": -96.7970},
  "finish": {"query": "Chicago, IL", "lat": 41.8781, "lon": -87.6298},
  "vehicle": {"range_miles": 500, "mpg": 10, "tank_gallons": 50, "start_fuel_level": 1.0},
  "planning": {"corridor_miles": 5, "stop_cost_usd": 5.0},
  "total_distance_miles": 925.4,
  "total_gallons": 92.54,
  "total_fuel_cost": 271.18,
  "fuel_stops": [
    {
      "station_id": 1234,
      "name": "PILOT TRAVEL CENTER #123",
      "address": "I-44, EXIT 4",
      "city": "Joplin",
      "state": "MO",
      "lat": 37.08,
      "lon": -94.51,
      "mile_marker": 412.7,
      "detour_miles": 1.2,
      "price_per_gallon": 2.899,
      "gallons_purchased": 41.27,
      "cost": 119.64
    }
  ],
  "route": {"type": "Feature", "properties": {}, "geometry": {"type": "LineString", "coordinates": [[-96.80, 32.78]]}},
  "map_url": "/api/v1/route-plan/map/?start=Dallas%2C+TX&finish=Chicago%2C+IL",
  "meta": {"routing_calls": 1, "geocoding_calls": 0, "stations_in_corridor": 164, "routing_ms": 1036, "compute_ms": 42, "cache_hit": false}
}
```

**Errors**

| Status | When |
|---|---|
| 400 | Missing or invalid input, location outside the USA, unknown city. |
| 422 | Route found but no feasible fuel plan (gap > 500 miles), or no road route joins the points. |
| 502 | Routing or geocoding service failed or timed out. |

### 6.2 `GET /api/v1/route-plan/map/?start=…&finish=…`
Returns an HTML page with a Leaflet map: the route line, numbered fuel-stop markers with price popups, and a summary panel. Uses the same service layer and cache, so a map opened right after the JSON call costs 0 routing calls. Locations also accept `"lat,lon"` strings so coordinate inputs survive in `map_url`. Errors render as an HTML message with the API's status code.

### 6.3 `GET /health/`
Returns `{"status": "ok", "stations_loaded": 6620}`, or 503 if no stations are loaded (import not run).

## 7. Core algorithm

### 7.1 Route acquisition
1. Resolve `start` and `finish` to coordinates (gazetteer, then Nominatim fallback).
2. Check the cache key `route:{lat1:.4f},{lon1:.4f}:{lat2:.4f},{lon2:.4f}`. On a hit, skip steps 3, 7.2 and 7.3. The cache holds the thinned route and its matched stations, not the plan, so a request with a different `start_fuel_level` still costs no routing call; only the optimiser reruns.
3. Call OSRM once and store `geometry.coordinates` and `distance`.

### 7.2 Route preparation
1. Thin the polyline in one pass: keep a point once the road has run 0.5 miles past the last kept one. Coast to coast goes from 34.5k to 4.5k points in about 11 ms, and the line stays within 0.5 miles of the road. Douglas-Peucker was measured at about 160 ms on the same route (over the whole compute budget), and OSRM's `overview=simplified` strays over 5 miles from the road, wider than the corridor.
2. The same pass accumulates distance, giving a mile marker for every kept point. Markers are scaled to OSRM's road distance (they differ by under 0.2%) so the finish lines up.

### 7.3 Corridor matching (which stations are "on the way")
1. At startup, load all stations into memory and bucket them into a lat/lon grid of 0.25° cells.
2. Collect cells within the route's buffered bounding box.
3. For each candidate station, find the nearest route vertex using a per-route grid of route points (cells sized so the nearest vertex is always in the station's cell or a neighbour), then compute the perpendicular distance to the two adjacent segments.
4. Keep stations within the corridor width (default **5 miles**, configurable). Record each station's `mile_marker` and `detour_miles`.

Complexity: O(S_box + P) with S_box stations in the bounding box and P route points. This avoids an O(S × P) scan. Measured: about 19 ms coast to coast.

### 7.4 Fuel-stop optimisation (gas station problem with a stop cost)
Stations sorted by mile marker form a line from mile 0 to mile D. Tank capacity C = 50 gallons (500 miles). Starting fuel is `start_fuel_level × C`. Fuel cannot be bought at the start point itself.

**Objective:** minimise fuel spend plus a fixed `FUEL_STOP_COST` ($5, standing for the driver's time) per stop. Pure cheapest-fuel planning was tried first. It is solved exactly by a greedy, but it produced plans like Miami to Seattle with 20 stops, some buying under a gallon to save cents. With the stop cost, that route takes 8 stops for $3.71 more fuel. The stop cost only shapes the plan; `total_fuel_cost` is fuel money alone.

**Algorithm:** the greedy is not optimal once stops cost something, so the planner searches exactly. It relies on a known property (Khuller, Malekian and Mestre, "To fill or not to fill", 2007): some optimal plan buys, at every stop, either a full tank or just enough to reach its next stop. A stop is therefore reached with an empty tank, with starting fuel left over, or with a full tank less the distance from an earlier stop. So each station has a few arrival levels, not a continuum:

1. Stations at the same mile (same city centroid) collapse to the cheapest.
2. A forward pass checks every stretch is coverable; otherwise 422 with the gap location.
3. A dynamic programme over (station, arrival fuel), in mile order, keeps only the Pareto front of arrival levels (more fuel, or less cost). From each station it extends three moves: fill up, buy just enough to reach a later station empty, or finish. The just-enough move is found for all stations ahead in one sweep.
4. Back-pointers give the stops and gallons.

Measured: 3 to 11 ms on real routes (Dallas to Chicago, LA to New York, Miami to Seattle). A unit test checks the result against an exhaustive search on 600 random routes with stop costs from $0 to $10. Total cost is the sum of `gallons_purchased × price`.

**Starting tank assumption:** default `start_fuel_level = 1.0` (the truck leaves with a full tank, as a dispatched truck normally does). Total trip cost then counts fuel bought en route. The response also reports `total_gallons` for the whole trip, so a reviewer can see the fuel actually burned. This is stated in the README and is adjustable per request.

### 7.5 Detours
Detour miles to reach an off-route station are reported per stop but not added to the cost. Corridor width is small (5 miles), so the effect is minor. Noted as a known simplification.

## 8. Data model

```text
City
  id            PK
  name          varchar
  key           varchar, normalised name, unique with state
  state         char(2)
  lat, lon      float
  source        enum(gazetteer, nominatim)

FuelStation
  id            PK (OPIS Truckstop ID)
  name          varchar
  address       varchar
  city          varchar
  state         char(2), indexed
  rack_id       int
  price         decimal(12,8)
  lat, lon      float (city centroid)
```

SQLite is enough. PostGIS was considered and rejected: the in-memory grid index gives the needed speed for 6.6k stations without the operational overhead.

## 9. Performance plan

| Technique | Effect |
|---|---|
| Stations loaded once into memory at app startup (`AppConfig.ready`) | No DB query per request. |
| Grid spatial index for stations and route points | Corridor match in milliseconds. |
| Polyline thinning before matching | Fewer points to process. |
| Route and corridor cache (Django cache, locmem, 24 h, 1,000 entries) | Repeat requests skip OSRM and corridor matching: about 20 to 35 ms end to end. |
| Single OSRM call with GeoJSON geometry | No polyline decoding library needed. |
| `requests.Session` with keep-alive and 10 s timeout | Faster, bounded routing call. |
| Numbers rounded only at serialisation | Accurate totals. |

## 10. Error handling and resilience

| Case | Handling |
|---|---|
| OSRM timeout or 5xx | One retry with short backoff, then 502 with a clear message. |
| Location not found | 400 naming the input that failed. |
| No road route between the points | 422. |
| Nominatim fails during a request | 502, distinct from a bad input. |
| Location outside USA | 400. Check via gazetteer membership or a USA bounding box for coordinates. |
| No feasible plan | 422 with the mile range where the gap occurs. |
| Same start and finish | 200 with zero distance and zero stops. |
| Route shorter than the starting fuel range | 200 with zero stops and cost 0. |

## 11. Testing strategy

| Level | What | Tools |
|---|---|---|
| Unit | Optimiser on synthetic stations: cheaper-ahead, fill-up case, infeasible gap, exact-500 boundary, short route | pytest |
| Unit | Corridor matching: on-route, off-route, beyond corridor | pytest |
| Unit | Importer: Canada filter, duplicate collapse to min price, unmatched city report | pytest |
| Integration | Full endpoint with OSRM mocked from a recorded fixture; asserts one routing call | pytest-django, `responses` |
| Performance | Coast-to-coast plan compute time under 150 ms | pytest benchmark or timer assertion |
| Manual | Postman collection: Dallas to Chicago, LA to New York, Miami to Seattle, error cases | Postman |

## 12. Deliverables

- GitHub repository with README (setup, assumptions, API examples, design notes).
- Committed Census gazetteer zip and Nominatim cache, so setup needs no network geocoding.
- Postman collection.
- Loom video, 5 minutes or less:
  1. 0:00 to 0:30, problem and approach.
  2. 0:30 to 2:30, Postman demo: normal route, cached repeat (shows `routing_calls: 0`), error case, HTML map.
  3. 2:30 to 4:30, code walkthrough: importer, corridor matching, optimiser.
  4. 4:30 to 5:00, trade-offs and what I'd do next.

## 13. Delivery plan (3 days)

| Day | Work |
|---|---|
| 1 | Project setup, importer, gazetteer geocoding, Nominatim cache, station loader and grid index. |
| 2 | OSRM client, corridor matching, optimiser, API endpoint, unit tests. |
| 3 | Map view, caching, integration and performance tests, README, Postman collection, Loom. |

## 14. Risks and mitigations

| Risk | Mitigation |
|---|---|
| OSRM public demo is slow or rate-limited | Cache results; document how to point `OSRM_BASE_URL` at a self-hosted instance. |
| City-level geocoding puts a station a few miles off | Corridor width of 5 miles absorbs it; documented as a known limitation. |
| Some city names fail to match the gazetteer | Name normalisation (case, `ST`/`SAINT`, `FT`/`FORT`), then Nominatim fallback, then exclude and report. |
| Reviewers see many public solutions | Original implementation, clear reasoning in README, tests that prove optimality and the call budget. |

## 15. Open questions

1. Should the starting tank be full or empty? Default full, configurable per request.
2. Should detour miles count towards fuel used? Currently reported, not costed.
3. Should duplicate station rows keep the minimum or the latest price? No timestamp exists, so minimum is used.
