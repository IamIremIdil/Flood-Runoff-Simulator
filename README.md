# Terrain-Based Flood and Runoff Simulator with 3D Replay
(Notice: All code files will be revised + they're placeholders)

A config-driven hydrological decision-support tool that simulates rainfall runoff on real terrain and displays an animated 3D replay in the browser.

## Limitations (Decision Support Only)

- Uses 30 m global elevation data (small curbs, culverts, and underpasses are not resolved).
- Models **surface flow only** (no underground sewer or storm-drain network).
- Outputs are intended for **relative scenario comparisons**, not exact flood depth forecasting or emergency response.

## Quick Start (Docker)

```bash
docker compose up --build
```

Open http://localhost:8000 in your browser.

## Local Development (Without Docker)

```bash
cd backend
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
CONFIG_DIR=../configs DATA_CACHE_DIR=../data_cache FRONTEND_DIR=../frontend uvicorn app.main:app --reload
```

## Run Automated Tests

```bash
cd backend
pytest -v
```

## Adding a New Location

Create a new `.yaml` file in `configs/` with the site's WGS84 bounding box (west, south, east, north) and default rainfall settings. No code changes are required.

---

## Site Configuration Files (`configs/`)

### `configs/ayazaga_istanbul.yaml`

```yaml
site_id: "ayazaga_istanbul"
name: "Ayazağa District, Istanbul (Urban Validation Site)"
description: "Urban valley area in Sarıyer/Ayazağa for comparing flagged zones against the October 2026 flood."
bbox:
  west: 28.9750
  south: 41.1050
  east: 29.0050
  north: 41.1280
grid:
  resolution_m: 30.0
  max_dim: 100
data_sources:
  dem_source: "copernicus_glo30"   # copernicus_glo30 | local_geotiff | synthetic
  local_dem_path: null
  fetch_osm_buildings: true
  fetch_worldcover: true
  allow_synthetic_fallback: true
hydrology:
  default_rain_mm_hr: 65.0
  default_duration_min: 60.0
  building_burn_height_m: 10.0
  default_manning_n: 0.035
  default_infiltration_mm_hr: 5.0
solver:
  theta: 0.8                       # de Almeida et al. (2012) stability weighting
  cfl_alpha: 0.6
  output_frames: 24
  flood_threshold_m: 0.05
```
Notes: press Ctrl+F5, then press B to make the buildings see-through, and B again to bring them back. Press W to see the wireframe.

Future fixes: since every selected area is the same size, we should be able to have diff sizes. Make it that we can choose coordinates and auto translate those to yaml.
Inlets/drains should appear in front of buildings etc (hard to see them).
More realistic water physics/graphics.

extras:
Sign in page (chic, animated bg, including dark mode , dark mode with an indigo/navy close to github colors , and chic light mode with gold/brown accents) + accounts
3d earth object (lighter colored country borders, city borders slowly appear when zoomed in and slowly disappear when zoomed out) (rotatable with mouse hover), can select location (supported areas: Turkiye only)(selected location is highlighted from the corners), can zoom in/out with +/-
Better mouse hover mechanics with simulation + full screen feature
- all done

future stuff:

1. **What-ifs in Level 1.** Your report makes Level 1 the core and requires a what-if compared with the base run, but Level 1 currently ignores what-ifs.
2. **Buildings in Level 1.** They're added after flow directions are calculated, so water routes straight through them.
3. **Data attributions.** FR-15 is a Must, and FABDEM, WorldCover and OpenStreetMap require credit if you use their data.
4. **Ayazağa validation.** Mark observed flood points on the map and show how many fall inside flagged cells.
5. **Cache refresh.** Changing a site's config should rebuild its data.

For polish afterwards:

- a loading spinner with progress while terrain downloads or the solver runs
- a base / what-if / difference toggle
- animated rain that follows your intensity slider
- an "Export PNG" button for report screenshots

note:
The borders are downloaded when you first open the globe, so it needs internet. (check the province repository's licence.)
