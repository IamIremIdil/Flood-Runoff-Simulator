from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import rasterio
from pysheds.grid import Grid

from .config import SiteConfig
from .data_pipeline import SiteDataset
from .level1 import route_surface


@dataclass
class PreparedTerrain:
    dem_raw: np.ndarray            # Original DEM (m)
    dem_hydro: np.ndarray          # Pit-filled DEM + burned building obstacles (m)
    flow_accumulation: np.ndarray  # Level 1 upstream contributing cell count
    flow_acc_norm: np.ndarray      # Log-normalized [0..1] for visualization
    stream_mask: np.ndarray        # Boolean mask of derived stream channels
    grid: Grid                     # pysheds grid, reused by Level 1
    fdir: np.ndarray               # D8 flow directions


def _write_temp_dem(path: Path, dem: np.ndarray, ref_tif: Path) -> None:
    with rasterio.open(ref_tif) as src:
        profile = src.profile.copy()
    profile.update(dtype="float32", count=1, nodata=-9999.0)
    with rasterio.open(path, "w", **profile) as dst:
        dst.write(dem.astype(np.float32), 1)


def prepare_terrain_and_level1(dataset: SiteDataset, site: SiteConfig) -> PreparedTerrain:
    """
    Runs terrain conditioning and Level 1 flow accumulation using pysheds:
    1. Fill pits and depressions (Priority-Flood style conditioning)
    2. Resolve flats
    3. Compute D8 flow direction and upstream flow accumulation
    4. Burn OSM buildings into the hydrodynamic DEM as flow obstacles
    """
    grid = Grid.from_raster(str(dataset.dem_path))
    dem_raster = grid.read_raster(str(dataset.dem_path))

    pit_filled = grid.fill_pits(dem_raster)
    flooded = grid.fill_depressions(pit_filled)
    inflated = grid.resolve_flats(flooded)

    # D8 routing (standard ESRI direction map)
    dirmap = (64, 128, 1, 2, 4, 8, 16, 32)
    fdir = grid.flowdir(inflated, dirmap=dirmap)
    acc = grid.accumulation(fdir, dirmap=dirmap)

    dem_conditioned = np.asarray(inflated, dtype=np.float32)
    acc_arr = np.asarray(acc, dtype=np.float32)
    acc_arr = np.nan_to_num(acc_arr, nan=0.0, posinf=0.0, neginf=0.0)

    # Add the buildings listed in the YAML
    rows, cols = dataset.building_mask.shape
    for b in site.sample_buildings:
        r, c = int(b.row * (rows - 1)), int(b.col * (cols - 1))
        dataset.building_mask[r : r + b.size, c : c + b.size] = True

    # Fill the area with buildings, leaving a grid of narrow streets
    if site.building_density > 0:
        rr, cc = np.indices((rows, cols))
        street = (rr % 4 == 0) | (cc % 5 == 0)
        built = np.random.default_rng(42).random((rows, cols)) < site.building_density
        dataset.building_mask[built & ~street] = True

    # Burn buildings as obstacles for Level 2 surface flow
    dem_hydro = dem_conditioned.copy()
    if site.hydrology.building_burn_height_m > 0:
        dem_hydro[dataset.building_mask] += float(site.hydrology.building_burn_height_m)

    # Level 1 routes around buildings
    fdir = route_surface(grid, dem_hydro, dem_raster.viewfinder)
    acc_arr = np.nan_to_num(np.asarray(grid.accumulation(fdir, dirmap=dirmap), dtype=np.float32))

    # Log-scale normalization for clean visual display in Level 1 mode
    log_acc = np.log1p(np.maximum(acc_arr, 0.0))
    max_log = float(np.max(log_acc)) if np.max(log_acc) > 0 else 1.0
    acc_norm = (log_acc / max_log).astype(np.float32)

    # Derive stream network (top 8% of contributing area)
    stream_threshold = max(float(np.percentile(acc_arr, 92)), 5.0)
    stream_mask = acc_arr >= stream_threshold

    return PreparedTerrain(
        dem_raw=dataset.dem.copy(),
        dem_hydro=dem_hydro,
        flow_accumulation=acc_arr,
        flow_acc_norm=acc_norm,
        stream_mask=stream_mask,
        grid=grid,
        fdir=fdir,
    )