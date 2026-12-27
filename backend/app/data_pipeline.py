from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Tuple

import numpy as np
import planetary_computer
import pyproj
import rasterio
import requests
from pystac_client import Client
from rasterio.enums import Resampling
from rasterio.features import rasterize
from rasterio.transform import Affine, from_bounds
from rasterio.warp import reproject
from shapely.geometry import Polygon, shape
from shapely.ops import transform as shapely_transform

from .config import BBoxConfig, SiteConfig, get_cache_dir

logger = logging.getLogger(__name__)

# ESA WorldCover 10m class -> (Manning's n, infiltration mm/hr)
WORLDCOVER_HYDRO_LOOKUP: dict[int, Tuple[float, float]] = {
    10: (0.100, 25.0),  # Tree cover
    20: (0.070, 18.0),  # Shrubland
    30: (0.045, 15.0),  # Grassland
    40: (0.040, 14.0),  # Cropland
    50: (0.020, 2.0),   # Built-up (impervious)
    60: (0.030, 8.0),   # Bare / sparse vegetation
    70: (0.025, 2.0),   # Snow and ice
    80: (0.025, 0.0),   # Permanent water bodies
    90: (0.080, 5.0),   # Herbaceous wetland
    95: (0.100, 5.0),   # Mangroves
    100: (0.050, 12.0), # Moss and lichen
}


@dataclass
class SiteDataset:
    site_id: str
    dem: np.ndarray              # shape (rows, cols), elevation in meters
    manning_n: np.ndarray        # shape (rows, cols), Manning's roughness
    infiltration_ms: np.ndarray  # shape (rows, cols), infiltration rate in m/s
    building_mask: np.ndarray    # shape (rows, cols), bool
    dx: float                    # cell width in meters
    dy: float                    # cell height in meters
    crs: str                     # local UTM EPSG string
    transform: Affine
    dem_path: Path               # cached GeoTIFF for pysheds
    source_mode: str             # "real" or "synthetic_fallback"


def _utm_epsg_from_bbox(bbox: BBoxConfig) -> str:
    lon_c = (bbox.west + bbox.east) / 2.0
    lat_c = (bbox.south + bbox.north) / 2.0
    zone = int((lon_c + 180.0) / 6.0) + 1
    base = 32600 if lat_c >= 0 else 32700
    return f"EPSG:{base + zone}"


def _build_target_grid(site: SiteConfig) -> Tuple[int, int, Affine, float, float, str]:
    utm_crs = _utm_epsg_from_bbox(site.bbox)
    transformer = pyproj.Transformer.from_crs("EPSG:4326", utm_crs, always_xy=True)
    minx, miny = transformer.transform(site.bbox.west, site.bbox.south)
    maxx, maxy = transformer.transform(site.bbox.east, site.bbox.north)

    width_m = max(maxx - minx, 100.0)
    height_m = max(maxy - miny, 100.0)

    res = site.grid.resolution_m
    cols = max(16, int(round(width_m / res)))
    rows = max(16, int(round(height_m / res)))

    # Enforce browser and solver performance budget
    if max(rows, cols) > site.grid.max_dim:
        scale = site.grid.max_dim / float(max(rows, cols))
        rows = max(16, int(round(rows * scale)))
        cols = max(16, int(round(cols * scale)))

    dx = width_m / cols
    dy = height_m / rows
    transform = from_bounds(minx, miny, maxx, maxy, cols, rows)
    return rows, cols, transform, dx, dy, utm_crs


def _fetch_copernicus_dem(
    bbox: BBoxConfig, rows: int, cols: int, dst_transform: Affine, dst_crs: str
) -> np.ndarray:
    """Fetches Copernicus GLO-30 COG via Element84 Earth Search STAC (no API key required)."""
    catalog = Client.open("https://earth-search.aws.element84.com/v1")
    search = catalog.search(
        collections=["cop-dem-glo-30"],
        bbox=[bbox.west, bbox.south, bbox.east, bbox.north],
        max_items=4,
    )
    items = list(search.items())
    if not items:
        raise RuntimeError("No Copernicus GLO-30 tiles found for bounding box.")

    dst = np.full((rows, cols), np.nan, dtype=np.float32)
    for item in items:
        # The catalogue gives s3:// links, which need AWS setup. The same public files are served over https.
        href = item.assets["data"].href.replace(
            "s3://copernicus-dem-30m/", "https://copernicus-dem-30m.s3.amazonaws.com/"
        )
        with rasterio.open(href) as src:
            tmp = np.full((rows, cols), np.nan, dtype=np.float32)
            reproject(
                source=rasterio.band(src, 1),
                destination=tmp,
                src_transform=src.transform,
                src_crs=src.crs,
                dst_transform=dst_transform,
                dst_crs=dst_crs,
                resampling=Resampling.bilinear,
                src_nodata=src.nodata,
                dst_nodata=np.nan,
            )
            valid = ~np.isnan(tmp)
            dst[valid] = tmp[valid]

    if np.isnan(dst).all():
        raise RuntimeError("Reprojected DEM contains only NaN values.")
    if np.isnan(dst).any():
        dst = np.nan_to_num(dst, nan=float(np.nanmedian(dst)))
    return dst


def _fetch_worldcover_arrays(
    site: SiteConfig, rows: int, cols: int, dst_transform: Affine, dst_crs: str
) -> Tuple[np.ndarray, np.ndarray]:
    """Fetches ESA WorldCover 10m via Planetary Computer STAC and maps to Manning n & infiltration."""
    manning = np.full((rows, cols), site.hydrology.default_manning_n, dtype=np.float32)
    infil_mm_hr = np.full((rows, cols), site.hydrology.default_infiltration_mm_hr, dtype=np.float32)

    if not site.data_sources.fetch_worldcover:
        return manning, infil_mm_hr / (1000.0 * 3600.0)

    try:
        catalog = Client.open(
            "https://planetarycomputer.microsoft.com/api/stac/v1",
            modifier=planetary_computer.sign_inplace,  # file links must be signed
        )
        search = catalog.search(
            collections=["esa-worldcover"],
            bbox=[site.bbox.west, site.bbox.south, site.bbox.east, site.bbox.north],
            max_items=2,
        )
        items = list(search.items())
        if not items:
            return manning, infil_mm_hr / (1000.0 * 3600.0)

        lc = np.zeros((rows, cols), dtype=np.uint8)
        for item in items:
            href = item.assets["map"].href
            with rasterio.open(href) as src:
                tmp = np.zeros((rows, cols), dtype=np.uint8)
                reproject(
                    source=rasterio.band(src, 1),
                    destination=tmp,
                    src_transform=src.transform,
                    src_crs=src.crs,
                    dst_transform=dst_transform,
                    dst_crs=dst_crs,
                    resampling=Resampling.mode,
                )
                lc = np.where(tmp > 0, tmp, lc)

        for code, (n_val, inf_val) in WORLDCOVER_HYDRO_LOOKUP.items():
            mask = lc == code
            manning[mask] = n_val
            infil_mm_hr[mask] = inf_val
    except Exception as exc:
        logger.warning("WorldCover fetch skipped (%s); using site defaults.", exc)

    return manning, infil_mm_hr / (1000.0 * 3600.0)


def _fetch_osm_buildings(
    site: SiteConfig, rows: int, cols: int, dst_transform: Affine, dst_crs: str
) -> np.ndarray:
    """Fetches OSM building footprints via Overpass API and rasterizes them to the target grid."""
    if not site.data_sources.fetch_osm_buildings:
        return np.zeros((rows, cols), dtype=bool)

    b = site.bbox
    query = f"""
    [out:json][timeout:20];
    (
      way["building"]({b.south},{b.west},{b.north},{b.east});
    );
    out geom;
    """
    try:
        resp = requests.post(
            "https://overpass-api.de/api/interpreter",
            data={"data": query},
            headers={"User-Agent": "flood-runoff-simulator (student project)"},
            timeout=22,
        )
        resp.raise_for_status()
        elements = resp.json().get("elements", [])
        if not elements:
            return np.zeros((rows, cols), dtype=bool)

        transformer = pyproj.Transformer.from_crs("EPSG:4326", dst_crs, always_xy=True).transform
        geoms = []
        for el in elements:
            coords = [(pt["lon"], pt["lat"]) for pt in el.get("geometry", [])]
            if len(coords) >= 4:
                poly = Polygon(coords)
                if poly.is_valid and not poly.is_empty:
                    geoms.append((shapely_transform(transformer, poly), 1))

        if not geoms:
            return np.zeros((rows, cols), dtype=bool)

        burned = rasterize(
            geoms,
            out_shape=(rows, cols),
            transform=dst_transform,
            fill=0,
            dtype=np.uint8,
        )
        return burned.astype(bool)
    except Exception as exc:
        logger.warning("OSM building fetch failed (%s); continuing without buildings.", exc)
        return np.zeros((rows, cols), dtype=bool)


def _generate_synthetic_site(site: SiteConfig, rows: int, cols: int) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Deterministic valley terrain generator keyed by site_id for offline testing/fallback."""
    seed = int(hashlib.sha256(site.site_id.encode("utf-8")).hexdigest()[:8], 16)
    rng = np.random.default_rng(seed)

    y = np.linspace(-1.0, 1.0, rows)
    x = np.linspace(-1.0, 1.0, cols)
    xx, yy = np.meshgrid(x, y)

    # Sloped valley with a meandering central channel and two side tributaries
    meander = 0.18 * np.sin(3.2 * yy + rng.uniform(0, np.pi))
    valley = 32.0 * np.abs(xx - meander) ** 1.35
    longitudinal_slope = 18.0 * (1.0 - (yy + 1.0) / 2.0)
    tributary = -4.5 * np.exp(-((yy - 0.15 - 0.5 * xx) ** 2) / 0.03) * np.clip(xx, 0, 1)
    micro_relief = 1.5 * np.sin(6 * xx) * np.cos(5 * yy) + rng.normal(0, 0.25, (rows, cols))
    relief = site.data_sources.synthetic_relief
    dem = (25.0 + relief * (valley + longitudinal_slope + tributary) + micro_relief).astype(np.float32)

    # Place a few synthetic building blocks along valley flanks
    buildings = np.zeros((rows, cols), dtype=bool)
    for _ in range(18):
        br = int(rng.integers(rows // 6, rows - rows // 6))
        bc = int(rng.integers(cols // 6, cols - cols // 6))
        if abs(x[bc] - meander[br, bc]) > 0.12:
            buildings[br : br + 2, bc : bc + 2] = True

    manning = np.full((rows, cols), site.hydrology.default_manning_n, dtype=np.float32)
    manning[buildings] = 0.02
    infil = np.full((rows, cols), site.hydrology.default_infiltration_mm_hr, dtype=np.float32)
    infil[buildings] = 1.0
    return dem, manning, infil / (1000.0 * 3600.0), buildings


def _write_geotiff(path: Path, array: np.ndarray, transform: Affine, crs: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=array.shape[0],
        width=array.shape[1],
        count=1,
        dtype="float32",
        crs=crs,
        transform=transform,
        nodata=-9999.0,
    ) as dst:
        dst.write(array.astype(np.float32), 1)


def load_site_dataset(site: SiteConfig, force_refresh: bool = False) -> SiteDataset:
    """Downloads, clips, and caches all geospatial inputs for a site."""
    cache_site_dir = get_cache_dir() / site.site_id
    cache_site_dir.mkdir(parents=True, exist_ok=True)
    npz_path = cache_site_dir / "dataset.npz"
    dem_tif_path = cache_site_dir / "dem.tif"

    rows, cols, transform, dx, dy, utm_crs = _build_target_grid(site)

    if npz_path.exists() and dem_tif_path.exists() and not force_refresh:
        cached = np.load(npz_path, allow_pickle=False)
        return SiteDataset(
            site_id=site.site_id,
            dem=cached["dem"],
            manning_n=cached["manning_n"],
            infiltration_ms=cached["infiltration_ms"],
            building_mask=cached["building_mask"].astype(bool),
            dx=float(cached["dx"]),
            dy=float(cached["dy"]),
            crs=str(cached["crs"]),
            transform=transform,
            dem_path=dem_tif_path,
            source_mode=str(cached["source_mode"]),
        )

    source_mode = "real"
    try:
        if site.data_sources.dem_source == "synthetic":
            raise RuntimeError("Synthetic mode explicitly requested.")
        elif site.data_sources.dem_source == "local_geotiff" and site.data_sources.local_dem_path:
            with rasterio.open(site.data_sources.local_dem_path) as src:
                dem = np.full((rows, cols), np.nan, dtype=np.float32)
                reproject(
                    source=rasterio.band(src, 1),
                    destination=dem,
                    src_transform=src.transform,
                    src_crs=src.crs,
                    dst_transform=transform,
                    dst_crs=utm_crs,
                    resampling=Resampling.bilinear,
                )
                dem = np.nan_to_num(dem, nan=float(np.nanmedian(dem)))
        else:
            dem = _fetch_copernicus_dem(site.bbox, rows, cols, transform, utm_crs)

        manning_n, infiltration_ms = _fetch_worldcover_arrays(site, rows, cols, transform, utm_crs)
        building_mask = _fetch_osm_buildings(site, rows, cols, transform, utm_crs)
    except Exception as exc:
        if not site.data_sources.allow_synthetic_fallback:
            raise
        logger.warning("Falling back to synthetic terrain for '%s': %s", site.site_id, exc)
        dem, manning_n, infiltration_ms, building_mask = _generate_synthetic_site(site, rows, cols)
        source_mode = "synthetic_fallback"

    _write_geotiff(dem_tif_path, dem, transform, utm_crs)
    np.savez_compressed(
        npz_path,
        dem=dem,
        manning_n=manning_n,
        infiltration_ms=infiltration_ms,
        building_mask=building_mask.astype(np.uint8),
        dx=np.array(dx),
        dy=np.array(dy),
        crs=np.array(utm_crs),
        source_mode=np.array(source_mode),
    )

    return SiteDataset(
        site_id=site.site_id,
        dem=dem,
        manning_n=manning_n,
        infiltration_ms=infiltration_ms,
        building_mask=building_mask,
        dx=dx,
        dy=dy,
        crs=utm_crs,
        transform=transform,
        dem_path=dem_tif_path,
        source_mode=source_mode,
    )