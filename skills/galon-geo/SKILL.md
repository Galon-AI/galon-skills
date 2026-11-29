---
name: galon-geo
description: Add maps and location features with Galon Geo, built on OpenStreetMap data - geocoding and reverse geocoding in 17 languages, address autocomplete, places around a point, routes (driving, walking, cycling, two-wheeler, up to 25 waypoints), distance matrices, isochrones and vector map tiles. Use when an app needs coordinates for an address, a route, an ETA, the nearest driver or shop, a delivery zone or a map, or when a Galon Geo call fails. Covers the Galon MCP tools, the galon CLI and the REST API, the included monthly quota and the real limits.
license: MIT
---

# Location features with Galon Geo

Every answer is GeoJSON with its OpenStreetMap **attribution**: show it in your app.

## Tools

| Need | MCP tool (full or geo address; at the default address via `galon_call`) | REST |
|---|---|---|
| Address to coordinates | `geocode_address {q, limit, language, lat, lon, country}` | `GET /v1/geo/geocode` |
| Coordinates to address | `reverse_geocode {lat, lon}` | `GET /v1/geo/reverse` |
| Suggest while typing | `autocomplete_address {q}` (debounce about 300 ms) | `GET /v1/geo/autocomplete` |
| Places near a point | `search_places {lat, lon, q, category, radius}` | `GET /v1/geo/places/search` |
| Route | `get_route {profile, waypoints}` | `POST /v1/geo/route` |
| Many-to-many times | `get_distance_matrix {profile, sources, destinations}` | `POST /v1/geo/matrix` |
| Reachable area | `get_isochrone {profile, center, minutes or meters}` | `POST /v1/geo/isochrone` |
| Map | `get_map_style`, `get_map_tile` (`galon_call`) | `GET /v1/geo/styles/basemap`, `GET /v1/geo/tiles/{z}/{x}/{y}.mvt` |

Places in `waypoints`, `sources`, `destinations` and `center` accept `[lon, lat]` (GeoJSON order: **longitude
first**), `{"lat": .., "lon": ..}`, GPS text (`"51.5074, -0.1278"`) or an address (geocoded, counted as one geocode).

```json
{"profile": "driving", "waypoints": [[-0.1276, 51.5034], [-0.0754, 51.5055]]}
```

Profiles: `driving`, `walking`, `cycling`, `two_wheeler`. Languages of names: `en, fr, es, de, pt, it, ar, zh, ja, ko,
hi, bn, ru, id, sw, ha, yo`.

With `galon_call`, query parameters go in `params` by name and the JSON body of POST routes in `params.body`:
`{"action": "get_route", "params": {"body": {"profile": "walking", "waypoints": [...]}}}`.

CLI: `galon geo geocode-address`, `galon geo get-route --body '{...}'`, `galon geo get-distance-matrix`.

## In an app

Call Geo from the server (a Galon Function holding an API key with `geo:geocode` and `geo:route`), never with a key in
the browser. Cache geocodes of fixed addresses; debounce autocomplete. Map tiles are counted per tile.

## Check results before you trust them

- `get_distance_matrix` returns `null` where it found no path. Driving matrices have returned `null` for points that
  `get_route` could route: when a cell is `null`, confirm with `get_route` before telling a user "unreachable".
- A `422 geo_query_invalid` may not name the field: check the body against the tool schema (`waypoints`: 2 to 25
  places; `sources` required for a matrix; `center` for an isochrone).
- `get_isochrone` returns polygons smallest first.

## Approval model

Geo actions are reads billed by usage within the connection's spending limit: no approval page. You never approve
anything for the person; a refusal for balance or limit (`top_up_balance`, `raise_app_spend_limit`) is a person's step
on a Galon page: give the link and wait.

## Real limits

| Limit | Value |
|---|---|
| Included every month, per account, on every plan | 10,000 geocodes, 10,000 routes, 50,000 map tiles |
| Beyond | billed per request from the prepaid balance (`get_pricing`) |
| Waypoints per route | 2 to 25 |
| Usage this month | `galon_call get_geo_usage` |

## Common errors

| Code | Fix |
|---|---|
| `scope_missing` | Needs `geo:geocode` (geocode, reverse, places, autocomplete), `geo:route` (route, matrix, isochrone) or `geo:maps` (tiles) |
| `geo_query_invalid` (422) | Fix the body against the schema; longitude comes first in `[lon, lat]` |
| `null` in a matrix | No path found for that pair: verify with `get_route` |
| `top_up_balance` / `raise_app_spend_limit` | A person acts on a Galon page |
| `429` | Slow down and retry with backoff |

Sources: https://cloud.galon.ai/llms/geo.txt, the MCP tool schemas at https://api.galon.ai/v1/mcp/geo, OpenAPI at
https://api.galon.ai/v1/openapi.json. If they disagree with this skill, trust them and report it.
