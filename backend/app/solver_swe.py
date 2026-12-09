from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

import numpy as np

from .metrics import compute_simulation_metrics

GRAVITY = 9.81
H_MIN_FLOW = 1e-4


@dataclass
class SimulationResult:
    timestamps_s: list[float]
    depth_frames: list[np.ndarray]
    max_depth_map: np.ndarray
    metrics: dict[str, Any]


def run_shallow_water_simulation(
    dem: np.ndarray,
    manning_n: np.ndarray,
    infiltration_ms: np.ndarray,
    dx: float,
    dy: float,
    rain_mm_hr: float,
    duration_min: float,
    theta: float = 0.8,
    cfl_alpha: float = 0.6,
    output_frames: int = 24,
    flood_threshold_m: float = 0.05,
    inlet_capacity_m3s: Optional[np.ndarray] = None,
) -> SimulationResult:
    """
    Level 2 simplified 2D shallow-water solver based on the local inertial
    formulation of de Almeida et al. (2012), with an explicit positivity-preserving
    flux limiter to guarantee strict mass conservation (< 1% error).
    """
    rows, cols = dem.shape
    z = dem.astype(np.float64)
    n_grid = np.maximum(manning_n.astype(np.float64), 0.01)
    infil_grid = np.maximum(infiltration_ms.astype(np.float64), 0.0)
    inlet_grid = (
        np.maximum(inlet_capacity_m3s.astype(np.float64), 0.0)
        if inlet_capacity_m3s is not None
        else np.zeros((rows, cols), dtype=np.float64)
    )

    h = np.zeros((rows, cols), dtype=np.float64)
    # Unit discharges q (m^2/s) on staggered interior + boundary faces
    qx = np.zeros((rows, cols + 1), dtype=np.float64)
    qy = np.zeros((rows + 1, cols), dtype=np.float64)

    rain_ms = (rain_mm_hr / 1000.0) / 3600.0
    rain_duration_s = duration_min * 60.0
    # Simulate slightly past rainfall cessation so peak runoff wave propagates
    total_time_s = rain_duration_s * 1.25
    cell_area = dx * dy

    # Face-averaged Manning's n
    nx_int = 0.5 * (n_grid[:, :-1] + n_grid[:, 1:])
    ny_int = 0.5 * (n_grid[:-1, :] + n_grid[1:, :])

    capture_times = np.linspace(0.0, total_time_s, output_frames)
    next_capture_idx = 0

    frames: list[np.ndarray] = []
    timestamps: list[float] = []

    t = 0.0
    dt_max = 10.0
    dt_min = 0.1

    total_rain_vol = 0.0
    total_infil_vol = 0.0
    total_inlet_vol = 0.0
    total_outflow_vol = 0.0

    # Record initial t=0 frame
    frames.append(h.astype(np.float32).copy())
    timestamps.append(0.0)
    next_capture_idx = 1

    while t < total_time_s - 1e-6:
        h_max = float(np.max(h))
        wave_speed = np.sqrt(GRAVITY * max(h_max, 0.05))
        dt = cfl_alpha * min(dx, dy) / wave_speed
        dt = float(np.clip(dt, dt_min, dt_max))
        if t + dt > total_time_s:
            dt = total_time_s - t

        # 1. Rainfall input
        if t < rain_duration_s:
            rain_step_s = min(dt, rain_duration_s - t)
            rain_depth = rain_ms * rain_step_s
            h += rain_depth
            total_rain_vol += rain_depth * rows * cols * cell_area

        # 2. Local inertial momentum update (de Almeida et al., 2012)
        eta = z + h

        # --- X-direction interior faces (cols - 1 faces) ---
        h_flow_x = np.maximum(eta[:, :-1], eta[:, 1:]) - np.maximum(z[:, :-1], z[:, 1:])
        active_x = h_flow_x > H_MIN_FLOW
        hf_x = np.where(active_x, h_flow_x, 1.0)
        slope_x = (eta[:, 1:] - eta[:, :-1]) / dx

        qx_int = qx[:, 1:-1]
        qx_left = qx[:, :-2]
        qx_right = qx[:, 2:]
        qx_avg = theta * qx_int + 0.5 * (1.0 - theta) * (qx_left + qx_right)

        denom_x = 1.0 + GRAVITY * dt * (nx_int ** 2) * np.abs(qx_int) / (hf_x ** (7.0 / 3.0))
        qx_new = (qx_avg - GRAVITY * hf_x * dt * slope_x) / denom_x
        qx[:, 1:-1] = np.where(active_x, qx_new, 0.0)

        # --- Y-direction interior faces (rows - 1 faces) ---
        h_flow_y = np.maximum(eta[:-1, :], eta[1:, :]) - np.maximum(z[:-1, :], z[1:, :])
        active_y = h_flow_y > H_MIN_FLOW
        hf_y = np.where(active_y, h_flow_y, 1.0)
        slope_y = (eta[1:, :] - eta[:-1, :]) / dy

        qy_int = qy[1:-1, :]
        qy_up = qy[:-2, :]
        qy_down = qy[2:, :]
        qy_avg = theta * qy_int + 0.5 * (1.0 - theta) * (qy_up + qy_down)

        denom_y = 1.0 + GRAVITY * dt * (ny_int ** 2) * np.abs(qy_int) / (hf_y ** (7.0 / 3.0))
        qy_new = (qy_avg - GRAVITY * hf_y * dt * slope_y) / denom_y
        qy[1:-1, :] = np.where(active_y, qy_new, 0.0)

        # --- Open free-outflow boundaries (only allow outward flow) ---
        # West (col 0 outward is negative qx)
        qx[:, 0] = -np.where(h[:, 0] > H_MIN_FLOW, np.sqrt(GRAVITY * h[:, 0]) * h[:, 0] * 0.25, 0.0)
        # East (col -1 outward is positive qx)
        qx[:, -1] = np.where(h[:, -1] > H_MIN_FLOW, np.sqrt(GRAVITY * h[:, -1]) * h[:, -1] * 0.25, 0.0)
        # North (row 0 outward is negative qy)
        qy[0, :] = -np.where(h[0, :] > H_MIN_FLOW, np.sqrt(GRAVITY * h[0, :]) * h[0, :] * 0.25, 0.0)
        # South (row -1 outward is positive qy)
        qy[-1, :] = np.where(h[-1, :] > H_MIN_FLOW, np.sqrt(GRAVITY * h[-1, :]) * h[-1, :] * 0.25, 0.0)

        # 3. Positivity-preserving flux limiter (prevents negative depth & preserves exact mass)
        out_east = np.maximum(qx[:, 1:], 0.0) * (dt / dx)
        out_west = np.maximum(-qx[:, :-1], 0.0) * (dt / dx)
        out_south = np.maximum(qy[1:, :], 0.0) * (dt / dy)
        out_north = np.maximum(-qy[:-1, :], 0.0) * (dt / dy)

        total_out = out_east + out_west + out_south + out_north
        scale = np.where(total_out > h, np.divide(h, total_out, out=np.ones_like(h), where=total_out > 0), 1.0)

        # Apply limiting factor to outgoing faces of each cell
        qx[:, 1:] = np.where(qx[:, 1:] > 0.0, qx[:, 1:] * scale, qx[:, 1:])
        qx[:, :-1] = np.where(qx[:, :-1] < 0.0, qx[:, :-1] * scale, qx[:, :-1])
        qy[1:, :] = np.where(qy[1:, :] > 0.0, qy[1:, :] * scale, qy[1:, :])
        qy[:-1, :] = np.where(qy[:-1, :] < 0.0, qy[:-1, :] * scale, qy[:-1, :])

        # Track boundary outflow volume accurately after limiting
        outflow_step_vol = (
            np.sum(-qx[:, 0]) * dy
            + np.sum(qx[:, -1]) * dy
            + np.sum(-qy[0, :]) * dx
            + np.sum(qy[-1, :]) * dx
        ) * dt
        total_outflow_vol += float(outflow_step_vol)

        # 4. Continuity update
        div_x = (qx[:, 1:] - qx[:, :-1]) / dx
        div_y = (qy[1:, :] - qy[:-1, :]) / dy
        h = np.maximum(h - dt * (div_x + div_y), 0.0)

        # 5. Infiltration loss
        infil_depth = np.minimum(h, infil_grid * dt)
        h -= infil_depth
        total_infil_vol += float(np.sum(infil_depth) * cell_area)

        # 6. Drainage inlet sinks (what-if scenarios)
        if np.any(inlet_grid > 0.0):
            inlet_max_depth = (inlet_grid * dt) / cell_area
            drained_depth = np.minimum(h, inlet_max_depth)
            h -= drained_depth
            total_inlet_vol += float(np.sum(drained_depth) * cell_area)

        t += dt

        while next_capture_idx < len(capture_times) and t >= capture_times[next_capture_idx] - 1e-6:
            frames.append(h.astype(np.float32).copy())
            timestamps.append(round(t, 1))
            next_capture_idx += 1

    # Ensure final frame is always included
    if len(frames) < output_frames:
        frames.append(h.astype(np.float32).copy())
        timestamps.append(round(t, 1))

    metrics = compute_simulation_metrics(
        frames=frames,
        dx=dx,
        dy=dy,
        flood_threshold_m=flood_threshold_m,
        total_rain_vol_m3=total_rain_vol,
        total_infil_vol_m3=total_infil_vol,
        total_inlet_vol_m3=total_inlet_vol,
        total_outflow_vol_m3=total_outflow_vol,
    )

    return SimulationResult(
        timestamps_s=timestamps,
        depth_frames=frames,
        max_depth_map=np.max(np.stack(frames, axis=0), axis=0),
        metrics=metrics,
    )