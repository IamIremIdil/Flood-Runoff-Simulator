from __future__ import annotations

import numpy as np
from pysheds.view import Raster

DIRMAP = (64, 128, 1, 2, 4, 8, 16, 32)


def run_level1(prepared, dataset, rain_mm_hr, duration_min, flag_volume_m3):
    """Routes each cell's runoff (rain minus infiltration) downhill, in m3."""
    hours = duration_min / 60.0
    infil_mm_hr = dataset.infiltration_ms * 3_600_000.0
    runoff_m = np.maximum(rain_mm_hr - infil_mm_hr, 0.0) * hours / 1000.0
    cell_area = dataset.dx * dataset.dy

    weights = Raster((runoff_m * cell_area).astype(np.float64), viewfinder=prepared.fdir.viewfinder)
    volume = np.asarray(prepared.grid.accumulation(prepared.fdir, weights=weights, dirmap=DIRMAP))

    flagged = volume >= flag_volume_m3
    # Fixed scale: 0.5 means "at the threshold", so colours change with the rain
    display = np.clip(volume / (2.0 * flag_volume_m3), 0.0, 1.0)
    metrics = {
        "flagged_area_m2": round(float(flagged.sum() * cell_area), 1),
        "max_volume_m3": round(float(volume.max()), 1),
    }
    return display, metrics