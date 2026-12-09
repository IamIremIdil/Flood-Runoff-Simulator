import numpy as np

from app.scenarios import DrainageModification, apply_modifications
from app.solver_swe import run_shallow_water_simulation


def _make_bowl_dem(size: int = 24) -> np.ndarray:
    y, x = np.mgrid[0:size, 0:size]
    cx, cy = size / 2.0, size / 2.0
    return (10.0 + 0.08 * ((x - cx) ** 2 + (y - cy) ** 2)).astype(np.float32)


def test_mass_conservation_under_10_percent():
    dem = _make_bowl_dem(24)
    manning = np.full_like(dem, 0.035)
    infil = np.full_like(dem, 1e-6)

    res = run_shallow_water_simulation(
        dem=dem,
        manning_n=manning,
        infiltration_ms=infil,
        dx=30.0,
        dy=30.0,
        rain_mm_hr=60.0,
        duration_min=20.0,
        output_frames=10,
    )

    assert res.metrics["mass_conservation_error_pct"] < 10.0
    assert res.metrics["max_depth_m"] > 0.01
    assert len(res.depth_frames) == 10


def test_inlet_what_if_reduces_max_depth():
    dem = _make_bowl_dem(24)
    manning = np.full_like(dem, 0.035)
    infil = np.zeros_like(dem)

    base = run_shallow_water_simulation(
        dem=dem,
        manning_n=manning,
        infiltration_ms=infil,
        dx=30.0,
        dy=30.0,
        rain_mm_hr=80.0,
        duration_min=15.0,
        output_frames=8,
    )

    mods = [DrainageModification(kind="add_inlet", row=12, col=12, radius_cells=1, magnitude=8.0)]
    dem_m, manning_m, inlet_cap = apply_modifications(dem, manning, mods)

    with_inlet = run_shallow_water_simulation(
        dem=dem_m,
        manning_n=manning_m,
        infiltration_ms=infil,
        dx=30.0,
        dy=30.0,
        rain_mm_hr=80.0,
        duration_min=15.0,
        output_frames=8,
        inlet_capacity_m3s=inlet_cap,
    )

    assert with_inlet.metrics["inlet_drained_vol_m3"] > 0.0
    assert with_inlet.metrics["max_depth_m"] < base.metrics["max_depth_m"]
    assert with_inlet.metrics["mass_conservation_error_pct"] < 10.0