"""
Spatial neighbourhood definitions, distance weighting, and metric-grid utilities
for Bathymetrix-AI Surface Cleaning & Spatial Outlier Detection.
"""
from dataclasses import dataclass
import numpy as np


@dataclass
class NeighborhoodConfig:
    window_size: int = 5
    geometry: str = "square"          # "square" | "circular"
    search_radius_m: float = 0.0      # 0 -> auto from half-window * max(dx, dy)
    weighting: str = "none"           # "none" | "gaussian" | "idw"
    gaussian_sigma_m: float = 15.0    # h in exp(-d^2 / (2*h^2))
    idw_power: float = 2.0            # p in 1 / (d + eps)^p
    idw_eps: float = 1e-3             # eps in IDW
    min_valid_pct: float = 60.0       # Minimum % of valid neighbours required


def compute_valid_mask(arr: np.ndarray, nodata_val=None) -> np.ndarray:
    """Return boolean mask of finite, non-NoData cells."""
    valid = np.isfinite(arr)
    if nodata_val is not None and np.isfinite(nodata_val):
        valid &= (arr != float(nodata_val))
    valid &= (arr > -9000.0) & (arr < 9000.0)
    return valid


def apply_protection_mask(valid_mask: np.ndarray, protect_mask: np.ndarray = None) -> np.ndarray:
    """Cells inside protection mask are excluded from modification/rejection."""
    if protect_mask is None:
        return np.zeros_like(valid_mask, dtype=bool)
    return valid_mask & protect_mask.astype(bool)


def build_window_offsets(
    cfg: NeighborhoodConfig,
    dx: float,
    dy: float,
    include_center: bool = False,
):
    """
    Build relative row/col offsets, metric X/Y offsets, distances, and weights
    for a moving window. Excludes centre cell unless include_center=True.
    Returns (d_rows, d_cols, dx_m, dy_m, dist_m, weights, footprint_w_m, footprint_h_m).
    """
    w = int(cfg.window_size)
    if w < 3 or w % 2 == 0:
        raise ValueError(f"Window size must be an odd integer >= 3, got {w}")
    half = w // 2
    dx = abs(float(dx)) if dx and abs(float(dx)) > 0 else 1.0
    dy = abs(float(dy)) if dy and abs(float(dy)) > 0 else 1.0

    radius_m = float(cfg.search_radius_m)
    if cfg.geometry == "circular" and radius_m <= 0.0:
        radius_m = half * max(dx, dy) + 1e-9

    d_rows, d_cols, x_m, y_m, dists = [], [], [], [], []
    for dr in range(-half, half + 1):
        for dc in range(-half, half + 1):
            if not include_center and dr == 0 and dc == 0:
                continue
            xm = dc * dx
            ym = -dr * dy  # row increases southward -> North is +Y
            d = float(np.hypot(xm, ym))
            if cfg.geometry == "circular" and d > radius_m:
                continue
            d_rows.append(dr)
            d_cols.append(dc)
            x_m.append(xm)
            y_m.append(ym)
            dists.append(d)

    d_rows = np.asarray(d_rows, dtype=np.int32)
    d_cols = np.asarray(d_cols, dtype=np.int32)
    x_m = np.asarray(x_m, dtype=np.float64)
    y_m = np.asarray(y_m, dtype=np.float64)
    dists = np.asarray(dists, dtype=np.float64)

    if cfg.weighting == "gaussian":
        h = max(float(cfg.gaussian_sigma_m), 1e-6)
        weights = np.exp(-(dists ** 2) / (2.0 * h * h))
    elif cfg.weighting == "idw":
        eps = max(float(cfg.idw_eps), 1e-6)
        p = float(cfg.idw_power)
        weights = 1.0 / np.power(dists + eps, p)
    else:
        weights = np.ones_like(dists, dtype=np.float64)

    footprint_w_m = w * dx
    footprint_h_m = w * dy
    return d_rows, d_cols, x_m, y_m, dists, weights, footprint_w_m, footprint_h_m
