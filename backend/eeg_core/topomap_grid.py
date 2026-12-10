"""Interpolate ICA component weights on a 2D head grid for the UI."""

from __future__ import annotations

from typing import Any, Optional

import numpy as np
from scipy.interpolate import griddata

from eeg_core.montage import topomap_positions


def _head_radius_m(info) -> float:
    from mne.utils.check import _check_sphere

    sphere = _check_sphere(None, info)
    return float(sphere[3])


def _normalize_positions(pos: np.ndarray, info) -> np.ndarray:
    """Scale 2D electrode positions (m) so the head circle has radius 1."""
    head_r = _head_radius_m(info)
    if head_r <= 1e-12:
        head_r = 0.095
    pos_n = pos / head_r
    rmax = float(np.max(np.linalg.norm(pos_n, axis=1)))
    if not (0.85 <= rmax <= 1.05):
        emax = float(np.max(np.linalg.norm(pos, axis=1)))
        if emax > 1e-12:
            pos_n = pos / (emax / 0.95)
    return pos_n


def _head_disk_mask(xi: np.ndarray, yi: np.ndarray) -> np.ndarray:
    return (xi**2 + yi**2) <= 1.0


def _interpolate_on_disk(
    pos_n: np.ndarray,
    values: np.ndarray,
    xi: np.ndarray,
    yi: np.ndarray,
    disk: np.ndarray,
) -> np.ndarray:
    zi_cubic = griddata(pos_n, values, (xi, yi), method="cubic")
    zi = np.asarray(zi_cubic, dtype=float)
    need = disk & ~np.isfinite(zi)
    if np.any(need):
        zi_lin = griddata(pos_n, values, (xi, yi), method="linear")
        zi = np.where(np.isfinite(zi), zi, zi_lin)
        need = disk & ~np.isfinite(zi)
    if np.any(need):
        zi_near = griddata(pos_n, values, (xi, yi), method="nearest")
        zi = np.where(need, zi_near, zi)
    zi[~disk] = np.nan
    return zi


def compute_component_topomaps(
    info,
    ch_names: list[str],
    mixing_weights: np.ndarray,
    n_components: int,
    grid_size: int = 64,
) -> Optional[dict[str, Any]]:
    """
    mixing_weights: (n_channels, n_components) from MNE ICA.get_components().
    """
    pos_list = topomap_positions(info, ch_names)
    if pos_list is None:
        return None
    pos = np.asarray(pos_list, dtype=float)
    if pos.ndim != 2 or pos.shape[1] != 2:
        return None
    pos_n = _normalize_positions(pos, info)

    lin = np.linspace(-1.05, 1.05, grid_size)
    xi, yi = np.meshgrid(lin, lin)
    disk = _head_disk_mask(xi, yi)
    grids = []
    for c in range(n_components):
        if c >= mixing_weights.shape[1]:
            continue
        w_ch = mixing_weights[: pos.shape[0], c]
        zi = _interpolate_on_disk(pos_n, w_ch, xi, yi, disk)
        vmax = float(np.nanmax(np.abs(w_ch))) or 1e-12
        z_out = [[None if np.isnan(v) else float(v) for v in row] for row in zi]
        grids.append(
            {
                "component_index": c,
                "z": z_out,
                "x": lin.tolist(),
                "y": lin.tolist(),
                "vlim": vmax,
            }
        )

    return {
        "positions": [{"x": float(p[0]), "y": float(p[1])} for p in pos_n],
        "grids": grids,
        "grid_size": grid_size,
        "weights": mixing_weights.T.tolist(),
    }