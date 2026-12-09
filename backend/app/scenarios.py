from __future__ import annotations

from typing import Literal, Tuple

import numpy as np
from pydantic import BaseModel, Field


class DrainageModification(BaseModel):
    kind: Literal["add_inlet", "block_channel", "widen_channel"]
    row: int = Field(..., ge=0)
    col: int = Field(..., ge=0)
    radius_cells: int = Field(1, ge=0, le=10)
    # Parameter meaning depends on kind:
    # - add_inlet: drainage capacity in m^3/s (e.g. 2.5)
    # - block_channel: barrier height added to DEM in meters (e.g. 3.0)
    # - widen_channel: channel excavation depth subtracted from DEM in meters (e.g. 2.0)
    magnitude: float = Field(2.0, gt=0.0, le=50.0)


def apply_modifications(
    dem_hydro: np.ndarray,
    manning_n: np.ndarray,
    modifications: list[DrainageModification],
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    Returns modified copies of (dem_hydro, manning_n, inlet_capacity_m3s)
    for running what-if drainage scenarios without mutating the base terrain.
    """
    rows, cols = dem_hydro.shape
    dem_mod = dem_hydro.copy()
    manning_mod = manning_n.copy()
    inlet_cap = np.zeros((rows, cols), dtype=np.float32)

    rr, cc = np.ogrid[:rows, :cols]

    for mod in modifications:
        if not (0 <= mod.row < rows and 0 <= mod.col < cols):
            raise ValueError(f"Modification coordinate ({mod.row}, {mod.col}) is outside grid ({rows}x{cols}).")

        mask = (rr - mod.row) ** 2 + (cc - mod.col) ** 2 <= mod.radius_cells ** 2

        if mod.kind == "add_inlet":
            n_cells = int(np.sum(mask))
            inlet_cap[mask] += mod.magnitude / max(n_cells, 1)
        elif mod.kind == "block_channel":
            dem_mod[mask] += mod.magnitude
            manning_mod[mask] = np.maximum(manning_mod[mask], 0.12)
        elif mod.kind == "widen_channel":
            dem_mod[mask] -= mod.magnitude
            # Smoother concrete/cleared channel reduces hydraulic resistance
            manning_mod[mask] = np.minimum(manning_mod[mask], 0.018)

    return dem_mod, manning_mod, inlet_cap