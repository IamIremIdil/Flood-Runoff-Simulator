from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal, Optional

import numpy as np
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .config import list_site_configs, load_site_config
from .data_pipeline import load_site_dataset
from .level1 import run_level1
from .metrics import compare_metrics
from .scenarios import DrainageModification, apply_modifications
from .site_builder import router as site_router
from .solver_swe import run_shallow_water_simulation
from .terrain_prep import prepare_terrain_and_level1

app = FastAPI(
    title="Terrain-Based Flood & Runoff Simulator API",
    version="1.0.0",
    description="Decision-support flood runoff simulator with Level 1 flow accumulation and Level 2 shallow-water replay.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

FRONTEND_DIR = Path(os.getenv("FRONTEND_DIR", Path(__file__).resolve().parents[2] / "frontend"))


app.include_router(site_router)


class SimulationRequest(BaseModel):
    site_id: str
    mode: Literal["level1", "level2"] = "level2"
    rain_mm_hr: Optional[float] = Field(None, ge=0.0, le=500.0)
    duration_min: Optional[float] = Field(None, gt=0.0, le=720.0)
    modifications: list[DrainageModification] = Field(default_factory=list)
    compare_with_base: bool = True


def _round_grid(arr: np.ndarray, decimals: int = 3) -> list[list[float]]:
    return np.round(arr.astype(np.float64), decimals).tolist()


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/sites")
def get_sites() -> list[dict[str, Any]]:
    sites = list_site_configs()
    return [
        {
            "site_id": s.site_id,
            "name": s.name,
            "description": s.description,
            "bbox": s.bbox.model_dump(),
            "default_rain_mm_hr": s.hydrology.default_rain_mm_hr,
            "default_duration_min": s.hydrology.default_duration_min,
        }
        for s in sites
    ]


@app.get("/api/sites/{site_id}/terrain")
def get_site_terrain(site_id: str) -> dict[str, Any]:
    try:
        site = load_site_config(site_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    dataset = load_site_dataset(site)
    prepared = prepare_terrain_and_level1(dataset, site)
    rows, cols = prepared.dem_raw.shape

    return {
        "site_id": site.site_id,
        "name": site.name,
        "source_mode": dataset.source_mode,
        "rows": rows,
        "cols": cols,
        "dx": round(dataset.dx, 2),
        "dy": round(dataset.dy, 2),
        "crs": dataset.crs,
        "dem": _round_grid(prepared.dem_raw, 2),
        "dem_min": round(float(np.min(prepared.dem_raw)), 2),
        "dem_max": round(float(np.max(prepared.dem_raw)), 2),
        "buildings": dataset.building_mask.astype(int).tolist(),
        "building_height_m": site.hydrology.building_burn_height_m,
        "streams": prepared.stream_mask.astype(int).tolist(),
        "level1_flow_acc_norm": _round_grid(prepared.flow_acc_norm, 4),
    }


@app.post("/api/simulate")
def simulate(req: SimulationRequest) -> dict[str, Any]:
    try:
        site = load_site_config(req.site_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    dataset = load_site_dataset(site)
    prepared = prepare_terrain_and_level1(dataset, site)

    rain_mm_hr = req.rain_mm_hr if req.rain_mm_hr is not None else site.hydrology.default_rain_mm_hr
    duration_min = req.duration_min if req.duration_min is not None else site.hydrology.default_duration_min

    if req.mode == "level1":
        args = (prepared, dataset, rain_mm_hr, duration_min, site.hydrology.flag_volume_m3)
        display, metrics = run_level1(*args)
        comparison = None
        if req.modifications:
            base = metrics
            try:
                display, metrics = run_level1(*args, req.modifications)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc))
            comparison = {
                key: round(metrics[key] - base[key], 1) for key in ("flagged_area_m2", "max_volume_m3")
            }
        return {
            "site_id": site.site_id,
            "mode": "level1",
            "timestamps_s": [0.0],
            "frames": [_round_grid(display, 4)],
            "metrics": metrics,
            "comparison": comparison,
            "disclaimer": "Relative terrain-only comparison. No sewer network modelled.",
        }

    # Always run base scenario if comparing or if no modifications were supplied
    base_res = run_shallow_water_simulation(
        dem=prepared.dem_hydro,
        manning_n=dataset.manning_n,
        infiltration_ms=dataset.infiltration_ms,
        dx=dataset.dx,
        dy=dataset.dy,
        rain_mm_hr=rain_mm_hr,
        duration_min=duration_min,
        theta=site.solver.theta,
        cfl_alpha=site.solver.cfl_alpha,
        output_frames=site.solver.output_frames,
        flood_threshold_m=site.solver.flood_threshold_m,
    )

    if not req.modifications:
        return {
            "site_id": site.site_id,
            "mode": "level2",
            "rain_mm_hr": rain_mm_hr,
            "duration_min": duration_min,
            "timestamps_s": base_res.timestamps_s,
            "frames": [_round_grid(f, 3) for f in base_res.depth_frames],
            "metrics": base_res.metrics,
            "base_metrics": base_res.metrics,
            "comparison": None,
            "modified_dem": None,
            "disclaimer": "Decision-support tool only. Coarse 30 m DEM and surface-flow-only physics; results are relative comparisons.",
        }

    try:
        dem_mod, manning_mod, inlet_cap = apply_modifications(
            prepared.dem_hydro, dataset.manning_n, req.modifications
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    scen_res = run_shallow_water_simulation(
        dem=dem_mod,
        manning_n=manning_mod,
        infiltration_ms=dataset.infiltration_ms,
        dx=dataset.dx,
        dy=dataset.dy,
        rain_mm_hr=rain_mm_hr,
        duration_min=duration_min,
        theta=site.solver.theta,
        cfl_alpha=site.solver.cfl_alpha,
        output_frames=site.solver.output_frames,
        flood_threshold_m=site.solver.flood_threshold_m,
        inlet_capacity_m3s=inlet_cap,
    )

    diff = compare_metrics(base_res.metrics, scen_res.metrics) if req.compare_with_base else None

    return {
        "site_id": site.site_id,
        "mode": "level2",
        "rain_mm_hr": rain_mm_hr,
        "duration_min": duration_min,
        "timestamps_s": scen_res.timestamps_s,
        "frames": [_round_grid(f, 3) for f in scen_res.depth_frames],
        "metrics": scen_res.metrics,
        "base_metrics": base_res.metrics,
        "comparison": diff,
        "modified_dem": _round_grid(dem_mod, 2),
        "disclaimer": "Decision-support tool only. Coarse 30 m DEM and surface-flow-only physics; results are relative comparisons.",
    }


if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")

    @app.get("/")
    def serve_index() -> FileResponse:
        return FileResponse(str(FRONTEND_DIR / "index.html"))

from . import auth
app.include_router(auth.router)
app.middleware('http')(auth.guard)
