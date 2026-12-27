from __future__ import annotations

import os
from pathlib import Path
from typing import Literal, Optional

import yaml
from pydantic import BaseModel, Field, model_validator


class BBoxConfig(BaseModel):
    west: float = Field(..., ge=-180.0, le=180.0)
    south: float = Field(..., ge=-90.0, le=90.0)
    east: float = Field(..., ge=-180.0, le=180.0)
    north: float = Field(..., ge=-90.0, le=90.0)

    @model_validator(mode="after")
    def validate_bounds(self) -> "BBoxConfig":
        if self.east <= self.west or self.north <= self.south:
            raise ValueError("Invalid bounding box: east must exceed west and north must exceed south.")
        return self


class GridConfig(BaseModel):
    resolution_m: float = Field(30.0, gt=1.0, le=500.0)
    max_dim: int = Field(100, ge=16, le=250)


class DataSourcesConfig(BaseModel):
    dem_source: Literal["copernicus_glo30", "local_geotiff", "synthetic"] = "copernicus_glo30"
    local_dem_path: Optional[str] = None
    fetch_osm_buildings: bool = True
    fetch_worldcover: bool = True
    allow_synthetic_fallback: bool = True
    synthetic_relief: float = Field(1.0, gt=0.0, le=10.0)  # steepness of made-up terrain


class HydrologyConfig(BaseModel):
    default_rain_mm_hr: float = Field(50.0, ge=0.0, le=500.0)
    default_duration_min: float = Field(60.0, gt=0.0, le=720.0)
    building_burn_height_m: float = Field(10.0, ge=0.0, le=50.0)
    default_manning_n: float = Field(0.04, gt=0.005, le=0.5)
    default_infiltration_mm_hr: float = Field(10.0, ge=0.0, le=200.0)
    flag_volume_m3: float = Field(500.0, gt=0.0)


class SolverConfig(BaseModel):
    theta: float = Field(0.8, gt=0.0, le=1.0)
    cfl_alpha: float = Field(0.6, gt=0.05, le=0.9)
    output_frames: int = Field(24, ge=4, le=120)
    flood_threshold_m: float = Field(0.05, ge=0.001, le=2.0)


class SampleBuilding(BaseModel):
    row: float = Field(..., ge=0.0, le=1.0)  # 0 = north edge, 1 = south edge
    col: float = Field(..., ge=0.0, le=1.0)  # 0 = west edge, 1 = east edge
    size: int = Field(2, ge=1, le=10)        # width in grid cells


class SiteConfig(BaseModel):
    site_id: str
    name: str
    description: str = ""
    bbox: BBoxConfig
    grid: GridConfig = GridConfig()
    data_sources: DataSourcesConfig = DataSourcesConfig()
    hydrology: HydrologyConfig = HydrologyConfig()
    solver: SolverConfig = SolverConfig()
    sample_buildings: list[SampleBuilding] = []
    building_density: float = Field(0.0, ge=0.0, le=1.0)  # share of non-street cells built on


def get_config_dir() -> Path:
    return Path(os.getenv("CONFIG_DIR", Path(__file__).resolve().parents[2] / "configs"))


def get_cache_dir() -> Path:
    cache_dir = Path(os.getenv("DATA_CACHE_DIR", Path(__file__).resolve().parents[2] / "data_cache"))
    cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir


def list_site_configs() -> list[SiteConfig]:
    cfg_dir = get_config_dir()
    configs: list[SiteConfig] = []
    if not cfg_dir.exists():
        return configs
    for path in sorted(cfg_dir.glob("*.y*ml")):
        configs.append(load_site_config_from_path(path))
    return configs


def load_site_config_from_path(path: Path) -> SiteConfig:
    with path.open("r", encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    return SiteConfig(**raw)


def load_site_config(site_id: str) -> SiteConfig:
    for cfg in list_site_configs():
        if cfg.site_id == site_id:
            return cfg
    raise FileNotFoundError(f"No configuration found for site_id='{site_id}'.")