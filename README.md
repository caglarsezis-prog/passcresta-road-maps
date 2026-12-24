# PassCresta Road map data

Open map and routing data packs used by the PassCresta Road app. This repository contains **data only** — no application code.

## Contents
Each release holds one region pack:
- `<region>.valhalla.tar` — Valhalla 3.9.2 routing tile extract (offline routing).
- `<region>.pmtiles` — vector map tiles (Protomaps basemap schema).
- `catalog.json` (in this repository) — pack list with version, size, SHA-256 and download mirrors.

## License and attribution
The data is derived from **OpenStreetMap** and is available under the
[Open Database License (ODbL) 1.0](https://opendatacommons.org/licenses/odbl/1-0/).
© OpenStreetMap contributors — https://www.openstreetmap.org/copyright

Vector tiles follow the Protomaps basemap build (OpenStreetMap, ODbL; Natural Earth, public domain).
Routing tiles were produced with Valhalla (MIT) from Geofabrik extracts of OpenStreetMap.

Any public use of these packs must keep the attribution above and respect the ODbL.

## Shared assets (release `base-*`)
- `style-light.json`: map style generated with [@protomaps/basemaps](https://github.com/protomaps/basemaps) 5.7.2 (BSD-3-Clause).
- `font-*.pbf`: Noto Sans glyphs, SIL Open Font License 1.1 (`LICENSE-fonts-OFL.txt`).
- `sprite-*`: map icons derived from tangrams/icons, MIT (`LICENSE-sprites-MIT.txt`).

Every file in `catalog.json` has its size and SHA-256; the app rejects any file that does not match.

## Parking places (release `parking-*`)

RV sites, truck parking and rest areas for Europe (incl. Turkey) and the USA, extracted from
OpenStreetMap: `parking_<lat>_<lon>.json.gz`, one gzip JSON file per 5°×5° tile, plus
`parking_stats_*.json`. Each place keeps only facts tagged in OSM (category, position, name,
capacity, fee, size limits, water, electricity, showers, toilets, dump station, max stay);
missing facts are left out, never guessed. No availability or free-space guarantee.

License: ODbL 1.0, © OpenStreetMap contributors (see `LICENSE`).

## How the region data is built (`build/`, `.github/workflows/build-regions.yml`)

Open-data processing only, on free GitHub-hosted runners:
1. Geofabrik OpenStreetMap extracts for the region, plus a 0.5° strip of each neighbouring extract.
2. Valhalla 3.9.2 routing tiles (driving network) and the Protomaps daily basemap build (vector tiles).
3. Both are cut into small units on the 4° / 1° / 0.25° grid that Valhalla uses, packed into part
   files below 2 GiB, and listed with offset, size and SHA-256 in `index-<region>.json` (release `r-<region>-<date>`).
4. Border points (`gateways`) where main roads and ferries cross into a neighbouring region.
