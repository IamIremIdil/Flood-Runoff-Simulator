from __future__ import annotations

from typing import Any

import numpy as np


def compute_simulation_metrics(
    frames: list[np.ndarray],
    dx: float,
    dy: float,
    flood_threshold_m: float,
    total_rain_vol_m3: float,
    total_infil_vol_m3: float,
    total_inlet_vol_m3: float,
    total_outflow_vol_m3: float,
) -> dict[str, Any]:
    """Calculates peak flood metrics and mass-conservation error."""
    stack = np.stack(frames, axis=0)  # (T, rows, cols)
    max_depth_grid = np.max(stack, axis=0)
    final_h = frames[-1]

    cell_area_m2 = dx * dy
    stored_vol_m3 = float(np.sum(final_h) * cell_area_m2)

    total_accounted_m3 = (
        stored_vol_m3 + total_infil_vol_m3 + total_inlet_vol_m3 + total_outflow_vol_m3
    )
    if total_rain_vol_m3 > 1e-9:
        mass_error_pct = abs(total_rain_vol_m3 - total_accounted_m3) / total_rain_vol_m3 * 100.0
    else:
        mass_error_pct = 0.0

    flooded_cells_peak = int(np.sum(max_depth_grid >= flood_threshold_m))
    flooded_area_m2 = float(flooded_cells_peak * cell_area_m2)
    max_depth_m = float(np.max(max_depth_grid))
    mean_flood_depth_m = (
        float(np.mean(max_depth_grid[max_depth_grid >= flood_threshold_m]))
        if flooded_cells_peak > 0
        else 0.0
    )

    return {
        "max_depth_m": round(max_depth_m, 4),
        "mean_flooded_depth_m": round(mean_flood_depth_m, 4),
        "flooded_area_m2": round(flooded_area_m2, 1),
        "flooded_area_ha": round(flooded_area_m2 / 10000.0, 4),
        "flooded_cell_count": flooded_cells_peak,
        "total_rain_vol_m3": round(total_rain_vol_m3, 2),
        "stored_vol_m3": round(stored_vol_m3, 2),
        "infiltrated_vol_m3": round(total_infil_vol_m3, 2),
        "inlet_drained_vol_m3": round(total_inlet_vol_m3, 2),
        "boundary_outflow_vol_m3": round(total_outflow_vol_m3, 2),
        "mass_conservation_error_pct": round(mass_error_pct, 4),
    }


def compare_metrics(base: dict[str, Any], scenario: dict[str, Any]) -> dict[str, Any]:
    """Computes relative differences between a what-if scenario and the base run."""
    def pct_delta(new_val: float, old_val: float) -> float:
        if abs(old_val) < 1e-9:
            return 0.0
        return round(((new_val - old_val) / old_val) * 100.0, 2)

    return {
        "max_depth_delta_m": round(scenario["max_depth_m"] - base["max_depth_m"], 4),
        "max_depth_delta_pct": pct_delta(scenario["max_depth_m"], base["max_depth_m"]),
        "flooded_area_delta_m2": round(scenario["flooded_area_m2"] - base["flooded_area_m2"], 1),
        "flooded_area_delta_pct": pct_delta(scenario["flooded_area_m2"], base["flooded_area_m2"]),
        "inlet_drained_vol_m3": scenario["inlet_drained_vol_m3"],
    }