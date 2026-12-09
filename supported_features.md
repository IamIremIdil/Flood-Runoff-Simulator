# Complete Feature List (Aligned with my Report)

Although your schedule marks Level 2 as "if time allows", the codebase you received already implements both Level 1 and Level 2 so you can either submit Level 1 as your baseline or demo the full dynamic solver.

## Core Pipeline & Engineering Foundation (MVP)

- **Zero-Code Site Independence:** Run the simulator on any urban district or rural village worldwide by adding one `.yaml` file with a bounding box to `configs/`—no Python or JavaScript changes required.
- **Automated Global Data Pipeline:** Downloads, reprojects to local UTM coordinates, and caches Copernicus GLO-30 elevation (or a local FABDEM GeoTIFF), ESA WorldCover 10 m land cover, and OpenStreetMap building footprints.
- **Hydrological Terrain Preparation:** Fills DEM pits and depressions (`pysheds`), resolves flat regions, extracts the natural stream network, and burns OSM building footprints into the terrain as physical flow obstacles.
- **Decision-Support Disclaimers:** Displays explicit notices in the UI and API responses stating that underground sewers are not modeled, 30 m terrain is coarse, and outputs are meant for relative comparison rather than emergency response.
- **Reproducible Stack & Automated Tests:** Packaged with FastAPI + Docker (`docker-compose.yml`) and backed by `pytest` unit tests verifying config loading, terrain conditioning, and solver accuracy across two distinct sites (Ayazağa and a rural village).

## Level 1 Flow Accumulation & Validation (MVP Baseline)

- **D8 Flow Direction & Accumulation:** Calculates upstream contributing drainage area for every cell to reveal natural flow paths, valleys, and low-lying spots where runoff collects.
- **Interactive 3D Terrain & Runoff Overlay:** Projects normalized flow-accumulation heatmaps onto the 3D terrain mesh with a live vertical exaggeration slider.
- **Observed Flood Validation:** Supports comparing flagged accumulation zones against the observed October 2026 Ayazağa flood records.

## Level 2 Dynamic Flood & What-If Scenarios (If Time Allows — Already Implemented in Code)

- **Simplified 2D Shallow-Water Solver:** Simulates flood depth over time using the local inertial formulation (de Almeida et al., 2012) with adaptive CFL time-stepping and a positivity-preserving flux limiter keeping mass-conservation error under 10%.
- **Custom Design Storms:** Adjust rainfall intensity (mm/hr) and storm duration (min) via sliders to test different storm severities.
- **Click-on-3D What-If Drainage Editing:** Select a tool and click directly on the 3D terrain (via Three.js raycasting) to add drainage inlets (`add_inlet`), block a channel (`block_channel`), or widen/deepen a channel (`widen_channel`).
- **Animated 3D Replay & Base Run Comparison:** Play, pause, or scrub through flood depth frames over time with depth color coding alongside quantitative metrics (max flood depth, flooded area in m²/hectares, drained volume, mass error, and Δ percentage change relative to the unmodified base run).

---

# Root & Site Configuration Files

- **`docker-compose.yml`**: Defines the containerized FastAPI service, exposes port `8000`, and mounts `configs/`, `frontend/`, and `data_cache/` so changes to YAML files or UI code take effect without rebuilding the image.
- **`backend/Dockerfile` & `backend/requirements.txt`**: Installs OS-level geospatial libraries (`gdal-bin`, `libgdal-dev`) and pinned Python packages (`pysheds`, `rasterio`, `fastapi`, `numpy`, `scipy`, `pystac-client`) for reproducible execution.
- **`README.md` & `.gitignore`**: Documents setup commands, decision-support limitations, and how to add new locations, while excluding heavy auto-generated rasters (`data_cache/`, `*.tif`, `*.npz`) from Git.
- **`configs/ayazaga_istanbul.yaml` & `configs/sample_village.yaml`**: Store all location-specific inputs (WGS84 `bbox`, target resolution, default rainfall, and solver settings) so the simulation code contains zero hard-coded coordinates.

---

## Backend Core Modules (`backend/app/`)

### `backend/app/config.py`

Validates site YAML files using Pydantic models so malformed bounding boxes or invalid solver parameters are caught before running any simulation.

- `get_config_dir()` / `get_cache_dir()`: Resolves paths for YAML configs and cached rasters from environment variables or default project folders.
- `list_site_configs()`: Scans `configs/` for `.yaml`/`.yml` files and parses each into a `SiteConfig` object.
- `load_site_config()` / `load_site_config_from_path()`: Loads and validates a specific site configuration by `site_id`.

### `backend/app/data_pipeline.py`

Downloads, reprojects to local metric UTM coordinates, clips, and caches all geospatial inputs (`SiteDataset`) for any site bounding box.

- `load_site_dataset()`: Main entry point; loads cached `.npz`/`.tif` files from `data_cache/` if present, otherwise fetches real global datasets (with an automatic deterministic synthetic fallback if offline).
- `_utm_epsg_from_bbox()` / `_build_target_grid()`: Determines the local UTM zone from the site's center coordinates and builds a metric grid capped at `max_dim` for browser and solver speed.
- `_fetch_copernicus_dem()`: Queries Element84 Earth Search STAC for Copernicus GLO-30 elevation tiles and bilinearly reprojects them onto the target grid.
- `_fetch_worldcover_arrays()`: Queries Microsoft Planetary Computer STAC for ESA WorldCover 10 m land cover and maps classes (forest, built-up, cropland, water) to Manning's roughness (*n*) and soil infiltration rates.
- `_fetch_osm_buildings()`: Queries the OpenStreetMap Overpass API for building footprints within the bounding box and rasterizes them into a boolean obstacle mask.
- `_generate_synthetic_site()`: Generates a repeatable synthetic valley DEM and building layout keyed by `site_id` when testing offline.

### `backend/app/terrain_prep.py`

Conditions raw elevation data for hydrology and computes the Level 1 static runoff accumulation map (`PreparedTerrain`).

- `prepare_terrain_and_level1()`: Uses `pysheds` to fill DEM pits and depressions, resolve flat areas, compute D8 flow directions and upstream contributing area (`flow_accumulation`), extract a stream network mask, and add `building_burn_height_m` onto `dem_hydro` so water routes around buildings.

### `backend/app/solver_swe.py`

Implements the Level 2 dynamic 2D shallow-water solver (`SimulationResult`) to model flood depth across time.

- `run_shallow_water_simulation()`: Runs the time-stepping loop using the local inertial formulation (de Almeida et al., 2012) with adaptive CFL time steps, uniform rainfall input, a positivity-preserving flux limiter (preventing negative depths and keeping mass-conservation error under 10%), soil infiltration, drainage inlet sinks, and periodic frame snapshots.

### `backend/app/scenarios.py`

Applies interactive "what-if" drainage modifications to a copy of the terrain without altering cached base data.

- `apply_modifications()`: Clones `dem_hydro` and `manning_n`, then applies circular edits at clicked `(row, col)` cells for `add_inlet` (adds localized drainage sink capacity in m³/s), `block_channel` (raises elevation and roughness), or `widen_channel` (excavates elevation and lowers Manning's roughness).

### `backend/app/metrics.py`

Computes quantitative flood statistics, water-balance tracking, and before/after scenario deltas.

- `compute_simulation_metrics()`: Calculates peak flood depth, flooded area (m² and hectares above `flood_threshold_m`), total water volumes (rainfall, stored surface water, infiltrated, drained by inlets, and boundary outflow), and mass-conservation error percentage.
- `compare_metrics()`: Computes absolute (Δ) and percentage changes in peak depth and flooded area between a modified what-if run and the unmodified base run.

### `backend/app/main.py`

Exposes the FastAPI REST endpoints and serves the static frontend files.

- `health()` (`GET /api/health`): Basic service health check.
- `get_sites()` (`GET /api/sites`): Returns metadata and default rainfall values for all YAML configs in `configs/`.
- `get_site_terrain()` (`GET /api/sites/{site_id}/terrain`): Loads the site dataset, runs terrain preparation, and returns the DEM, building mask, streams, and normalized Level 1 flow accumulation grid.
- `simulate()` (`POST /api/simulate`): Runs Level 1 or Level 2 simulations (running both base and modified simulations whenever `modifications` are provided) and returns depth frames, timestamps, metrics, base comparisons, and decision-support disclaimers.
- `serve_index()` (`GET /`): Serves `frontend/index.html` at the root URL.

---

## Automated Test Suite (`backend/tests/`)

- **`backend/tests/test_config.py`**: Verifies site independence (`test_two_distinct_sites_loaded_from_yaml()`, `test_site_config_validation()`) by confirming both `ayazaga_istanbul` and `sample_village` load cleanly from YAML with distinct bounding boxes.
- **`backend/tests/test_terrain.py`**: Verifies `pysheds` conditioning and Level 1 flow accumulation (`test_level1_flow_accumulation_runs_for_both_sites()`) across both sites, asserting normalized `[0, 1]` bounds and non-empty stream networks.
- **`backend/tests/test_solver.py`**: Verifies numerical accuracy and physical behavior (`test_mass_conservation_under_10_percent()`, `test_inlet_what_if_reduces_max_depth()`), ensuring mass error stays below 10% and adding a drainage inlet lowers peak water depth.

---

## Frontend 3D Replay Viewer (`frontend/`)

- **`frontend/index.html` & `frontend/style.css`**: Builds the dark split-screen interface (sidebar controls, Three.js viewport, bottom timeline scrubber, depth color legend, and decision-support notice) and loads Three.js via a browser-native `<script type="importmap">`.
- **`frontend/app.js`**: Manages API requests, 3D mesh generation, raycast terrain editing, and frame animation.
  - `loadSites()` / `loadSiteTerrain()`: Populates the site dropdown and fetches terrain/building arrays from `/api/sites/{site_id}/terrain`.
  - `buildTerrainMeshes()`: Constructs a vertex-colored 3D terrain mesh (`THREE.PlaneGeometry`) scaled by vertical exaggeration, alongside a translucent water surface mesh.
  - `renderWaterFrame()`: Updates water mesh vertex heights and depth color gradients (`depthToColor()`) for the selected timeline frame or Level 1 flow-accumulation heatmap.
  - `pointerdown` listener & `rebuildMarkers()`: Uses `THREE.Raycaster` to map mouse clicks on the 3D terrain into grid `(row, col)` coordinates for what-if tools and places color-coded 3D sphere markers.
  - `runSimulation()` & `renderMetrics()`: Sends storm parameters and modification lists to `POST /api/simulate` and renders peak metrics alongside green/red comparison deltas against the base run.
  - `animate()`: Runs the `requestAnimationFrame` render loop and steps through simulation frames when playback is active.