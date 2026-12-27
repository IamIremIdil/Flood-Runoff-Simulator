from __future__ import annotations

import numpy as np
from pysheds.view import Raster, ViewFinder

from .scenarios import apply_modifications

DIRMAP = (64, 128, 1, 2, 4, 8, 16, 32)  # N, NE, E, SE, S, SW, W, NW
STEPS = dict(zip(DIRMAP, [(-1, 0), (-1, 1), (0, 1), (1, 1), (1, 0), (1, -1), (0, -1), (-1, -1)]))


def route_surface(grid, dem, like):
    """D8 directions for a surface that already contains buildings or what-if edits."""
    view = ViewFinder(affine=like.affine, shape=like.shape, crs=like.crs, nodata=np.float64(-9999))
    surface = Raster(np.asarray(dem, dtype=np.float64), viewfinder=view)
    filled = grid.fill_depressions(grid.fill_pits(surface))
    return grid.flowdir(grid.resolve_flats(filled), dirmap=DIRMAP)


def _accumulate(fdir, runoff, capacity):
    """Passes volume downhill (upstream cells first); inlets remove up to their capacity."""
    rows, cols = runoff.shape
    down = np.full(rows * cols, -1)
    for i, code in enumerate(np.asarray(fdir).ravel()):
        if int(code) in STEPS:
            r, c = i // cols + STEPS[int(code)][0], i % cols + STEPS[int(code)][1]
            if 0 <= r < rows and 0 <= c < cols:
                down[i] = r * cols + c
    waiting = np.bincount(down[down >= 0], minlength=down.size)
    volume, cap, drained = runoff.ravel().copy(), capacity.ravel(), 0.0
    ready = list(np.flatnonzero(waiting == 0))
    while ready:
        i = ready.pop()
        taken = min(volume[i], cap[i])
        volume[i] -= taken
        drained += taken
        j = down[i]
        if j >= 0:
            volume[j] += volume[i]
            waiting[j] -= 1
            if waiting[j] == 0:
                ready.append(j)
    return volume.reshape(rows, cols), drained


def run_level1(prepared, dataset, rain_mm_hr, duration_min, flag_volume_m3, modifications=()):
    """Routes each cell's runoff (rain minus infiltration) downhill, in m3."""
    infil_mm_hr = dataset.infiltration_ms * 3_600_000.0
    cell_area = dataset.dx * dataset.dy
    runoff = np.maximum(rain_mm_hr - infil_mm_hr, 0.0) * duration_min / 60.0 / 1000.0 * cell_area
    fdir, capacity = prepared.fdir, np.zeros(runoff.shape)

    if modifications:
        dem, _, inlets = apply_modifications(prepared.dem_hydro, dataset.manning_n, modifications)
        capacity = inlets * duration_min * 60.0  # m3/s over the storm
        if any(m.kind != "add_inlet" for m in modifications):
            fdir = route_surface(prepared.grid, dem, prepared.fdir)

    volume, drained = _accumulate(fdir, runoff.astype(np.float64), capacity.astype(np.float64))
    flagged = volume >= flag_volume_m3
    # Fixed scale: 0.5 means "at the threshold", so colours change with the rain
    display = np.clip(volume / (2.0 * flag_volume_m3), 0.0, 1.0)
    metrics = {
        "flagged_area_m2": round(float(flagged.sum() * cell_area), 1),
        "max_volume_m3": round(float(volume.max()), 1),
        "inlet_drained_vol_m3": round(float(drained), 1),
    }
    return display, metrics
