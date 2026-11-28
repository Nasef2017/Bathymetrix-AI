"""
Vectorized and tiled implementations of F01-F11 bathymetric spatial outlier
detection and smoothing algorithms in float64.
"""
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
import numpy as np
from .neighborhood import NeighborhoodConfig, build_window_offsets, compute_valid_mask

EPS = 1e-9

METHOD_REGISTRY = {
    "F01": "Slope Filter",
    "F02": "Local Mean Deviation",
    "F03": "Local Median Deviation",
    "F04": "Local Z-Score",
    "F05": "Local MAD",
    "F06": "Local Plane Fitting",
    "F07": "Huber Robust Plane Fitting",
    "F08": "Robust Surface Residual MAD",
    "F09": "Multi-Scale Outlier Detection",
    "F10": "Multi-Method Consensus",
    "F11": "Conventional Median Smoothing",
}


@dataclass
class DetectorParams:
    method_id: str = "F08"
    neighborhood: NeighborhoodConfig = field(default_factory=NeighborhoodConfig)
    vertical_convention: str = "negative_down"  # "negative_down" | "positive_down"
    direction: str = "both"                     # "both" | "spikes" | "pits"

    # F01
    slope_max_deg: float = 35.0
    slope_estimator: str = "horn"               # "horn" | "max_neighbour"

    # F02, F03, F06, F07
    threshold_m: float = 1.0

    # F04, F05, F08
    k_multiplier: float = 3.5
    zscore_k: float = 3.0
    t_min_m: float = 0.5

    # F06
    plane_residual_mode: str = "vertical"       # "vertical" | "perpendicular"

    # F07, F08
    huber_delta: float = 1.345
    huber_max_iter: int = 20
    huber_tol: float = 1e-5
    enable_depth_tolerance: bool = False
    depth_alpha_m: float = 0.25
    depth_beta: float = 0.02

    # F09
    multiscale_windows: Tuple[int, ...] = (3, 5, 7)
    multiscale_base: str = "F08"
    multiscale_strategy: str = "majority"       # "any" | "majority" | "all" | "custom"
    multiscale_tau: float = 2.0 / 3.0
    multiscale_min_valid_scales: int = 2

    # F10
    consensus_methods: Tuple[str, ...] = ("F03", "F05", "F07", "F08")
    consensus_strategy: str = "majority"        # "or" | "majority" | "and" | "weighted"
    consensus_tau: float = 0.60
    consensus_weights: Optional[Dict[str, float]] = None

    # F11
    f11_window: int = 3


def _extract_neighbour_cube(
    arr: np.ndarray,
    valid: np.ndarray,
    d_rows: np.ndarray,
    d_cols: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Build (N_nbrs, H, W) arrays of neighbour values and validity flags
    using zero-copy/shifted slices (no Python pixel loop).
    """
    h, w = arr.shape
    n_nbrs = len(d_rows)
    vals = np.full((n_nbrs, h, w), np.nan, dtype=np.float64)
    v_mask = np.zeros((n_nbrs, h, w), dtype=bool)

    for idx, (dr, dc) in enumerate(zip(d_rows, d_cols)):
        r_src0 = max(0, dr)
        r_src1 = min(h, h + dr)
        c_src0 = max(0, dc)
        c_src1 = min(w, w + dc)

        r_dst0 = max(0, -dr)
        r_dst1 = r_dst0 + (r_src1 - r_src0)
        c_dst0 = max(0, -dc)
        c_dst1 = c_dst0 + (c_src1 - c_src0)

        if r_src1 > r_src0 and c_src1 > c_src0:
            vals[idx, r_dst0:r_dst1, c_dst0:c_dst1] = arr[r_src0:r_src1, c_src0:c_src1]
            v_mask[idx, r_dst0:r_dst1, c_dst0:c_dst1] = valid[r_src0:r_src1, c_src0:c_src1]

    vals[~v_mask] = np.nan
    return vals, v_mask


def _directional_flag(
    signed_res: np.ndarray,
    raw_flag: np.ndarray,
    direction: str,
    vertical_convention: str,
) -> np.ndarray:
    """
    signed_res = Zi - Z_ref.
    For negative_down (elevations): shallower spike has Zi > Z_ref -> signed_res > 0;
      deeper pit has Zi < Z_ref -> signed_res < 0.
    For positive_down (depths): shallower spike has Zi < Z_ref -> signed_res < 0;
      deeper pit has Zi > Z_ref -> signed_res > 0.
    """
    if direction == "both":
        return raw_flag
    if vertical_convention == "positive_down":
        is_spike = signed_res < 0.0
        is_pit = signed_res > 0.0
    else:
        is_spike = signed_res > 0.0
        is_pit = signed_res < 0.0

    if direction == "spikes":
        return raw_flag & is_spike
    if direction == "pits":
        return raw_flag & is_pit
    return raw_flag


def _run_f01_slope(arr: np.ndarray, valid: np.ndarray, dx: float, dy: float, p: DetectorParams) -> Dict[str, np.ndarray]:
    h, w = arr.shape
    slope_deg = np.full((h, w), np.nan, dtype=np.float64)
    insufficient = np.zeros((h, w), dtype=bool)

    if p.slope_estimator == "horn":
        # Horn's 3x3 requires all 8 outer neighbours valid so missing NoData boundaries
        # never fabricate artificial steep slopes.
        offsets_3x3 = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]
        dr = np.array([o[0] for o in offsets_3x3], dtype=np.int32)
        dc = np.array([o[1] for o in offsets_3x3], dtype=np.int32)
        cube, v_cube = _extract_neighbour_cube(arr, valid, dr, dc)
        all8 = valid & np.all(v_cube, axis=0)
        z1, z2, z3, z4, z6, z7, z8, z9 = [cube[i] for i in range(8)]
        gx = ((z3 + 2.0 * z6 + z9) - (z1 + 2.0 * z4 + z7)) / (8.0 * dx)
        gy = ((z7 + 2.0 * z8 + z9) - (z1 + 2.0 * z2 + z3)) / (8.0 * dy)
        s = np.degrees(np.arctan(np.hypot(gx, gy)))
        slope_deg[all8] = s[all8]
        insufficient = valid & (~all8)
    else:
        d_rows, d_cols, _, _, dists, _, _, _ = build_window_offsets(p.neighborhood, dx, dy, include_center=False)
        cube, v_cube = _extract_neighbour_cube(arr, valid, d_rows, d_cols)
        n_valid = np.sum(v_cube, axis=0)
        min_req = max(1, int(np.ceil(len(d_rows) * (p.neighborhood.min_valid_pct / 100.0))))
        support = valid & (n_valid >= min_req)
        insufficient = valid & (~support)
        diffs = np.abs(arr[None, :, :] - cube) / dists[:, None, None]
        diffs[~v_cube] = -1.0
        max_tan = np.max(diffs, axis=0)
        s = np.degrees(np.arctan(np.maximum(max_tan, 0.0)))
        slope_deg[support] = s[support]

    flagged = valid & np.isfinite(slope_deg) & (slope_deg > float(p.slope_max_deg))
    return {
        "flagged": flagged,
        "insufficient": insufficient,
        "fit_failed": np.zeros((h, w), dtype=bool),
        "slope": slope_deg,
    }


def _run_f02_mean(arr: np.ndarray, valid: np.ndarray, dx: float, dy: float, p: DetectorParams) -> Dict[str, np.ndarray]:
    d_rows, d_cols, _, _, _, weights, _, _ = build_window_offsets(p.neighborhood, dx, dy, include_center=False)
    cube, v_cube = _extract_neighbour_cube(arr, valid, d_rows, d_cols)
    n_valid = np.sum(v_cube, axis=0)
    min_req = max(1, int(np.ceil(len(d_rows) * (p.neighborhood.min_valid_pct / 100.0))))
    support = valid & (n_valid >= min_req)
    insufficient = valid & (~support)

    w_3d = weights[:, None, None] * v_cube
    w_sum = np.sum(w_3d, axis=0)
    val_sum = np.nansum(np.where(v_cube, cube * w_3d, 0.0), axis=0)
    local_mean = np.full_like(arr, np.nan, dtype=np.float64)
    ok = support & (w_sum > EPS)
    local_mean[ok] = val_sum[ok] / w_sum[ok]

    signed_res = arr - local_mean
    abs_res = np.abs(signed_res)
    raw_flag = ok & (abs_res > float(p.threshold_m))
    flagged = _directional_flag(signed_res, raw_flag, p.direction, p.vertical_convention)
    return {
        "flagged": flagged,
        "insufficient": insufficient,
        "fit_failed": np.zeros_like(valid, dtype=bool),
        "local_surface": local_mean,
        "residual": abs_res,
        "signed_residual": signed_res,
    }


def _run_f03_median(arr: np.ndarray, valid: np.ndarray, dx: float, dy: float, p: DetectorParams) -> Dict[str, np.ndarray]:
    d_rows, d_cols, _, _, _, _, _, _ = build_window_offsets(p.neighborhood, dx, dy, include_center=False)
    cube, v_cube = _extract_neighbour_cube(arr, valid, d_rows, d_cols)
    n_valid = np.sum(v_cube, axis=0)
    min_req = max(1, int(np.ceil(len(d_rows) * (p.neighborhood.min_valid_pct / 100.0))))
    support = valid & (n_valid >= min_req)
    insufficient = valid & (~support)

    local_med = np.full_like(arr, np.nan, dtype=np.float64)
    if np.any(support):
        local_med[support] = np.nanmedian(cube[:, support], axis=0)

    signed_res = arr - local_med
    abs_res = np.abs(signed_res)
    raw_flag = support & (abs_res > float(p.threshold_m))
    flagged = _directional_flag(signed_res, raw_flag, p.direction, p.vertical_convention)
    return {
        "flagged": flagged,
        "insufficient": insufficient,
        "fit_failed": np.zeros_like(valid, dtype=bool),
        "local_surface": local_med,
        "residual": abs_res,
        "signed_residual": signed_res,
    }


def _run_f04_zscore(arr: np.ndarray, valid: np.ndarray, dx: float, dy: float, p: DetectorParams) -> Dict[str, np.ndarray]:
    d_rows, d_cols, _, _, _, _, _, _ = build_window_offsets(p.neighborhood, dx, dy, include_center=False)
    cube, v_cube = _extract_neighbour_cube(arr, valid, d_rows, d_cols)
    n_valid = np.sum(v_cube, axis=0)
    min_req = max(2, int(np.ceil(len(d_rows) * (p.neighborhood.min_valid_pct / 100.0))))
    support = valid & (n_valid >= min_req)
    insufficient = valid & (~support)

    local_mean = np.full_like(arr, np.nan, dtype=np.float64)
    local_std = np.full_like(arr, np.nan, dtype=np.float64)
    zscore = np.full_like(arr, np.nan, dtype=np.float64)

    if np.any(support):
        c_sup = cube[:, support]
        mu = np.nanmean(c_sup, axis=0)
        sd = np.nanstd(c_sup, axis=0, ddof=1)
        local_mean[support] = mu
        local_std[support] = sd
        zscore[support] = np.abs(arr[support] - mu) / np.maximum(sd, EPS)

    signed_res = arr - local_mean
    abs_res = np.abs(signed_res)
    raw_flag = support & (zscore > float(p.zscore_k)) & (abs_res > float(p.t_min_m))
    flagged = _directional_flag(signed_res, raw_flag, p.direction, p.vertical_convention)
    return {
        "flagged": flagged,
        "insufficient": insufficient,
        "fit_failed": np.zeros_like(valid, dtype=bool),
        "local_surface": local_mean,
        "local_std": local_std,
        "score": zscore,
        "residual": abs_res,
    }


def _run_f05_mad(arr: np.ndarray, valid: np.ndarray, dx: float, dy: float, p: DetectorParams) -> Dict[str, np.ndarray]:
    d_rows, d_cols, _, _, _, _, _, _ = build_window_offsets(p.neighborhood, dx, dy, include_center=False)
    cube, v_cube = _extract_neighbour_cube(arr, valid, d_rows, d_cols)
    n_valid = np.sum(v_cube, axis=0)
    min_req = max(3, int(np.ceil(len(d_rows) * (p.neighborhood.min_valid_pct / 100.0))))
    support = valid & (n_valid >= min_req)
    insufficient = valid & (~support)

    local_med = np.full_like(arr, np.nan, dtype=np.float64)
    mad = np.full_like(arr, np.nan, dtype=np.float64)
    mzs = np.full_like(arr, np.nan, dtype=np.float64)
    thresh = np.full_like(arr, np.nan, dtype=np.float64)

    if np.any(support):
        c_sup = cube[:, support]
        med = np.nanmedian(c_sup, axis=0)
        mad_v = np.nanmedian(np.abs(c_sup - med[None, :]), axis=0)
        sigma_r = 1.4826 * mad_v
        t_v = np.maximum(float(p.t_min_m), float(p.k_multiplier) * sigma_r)
        local_med[support] = med
        mad[support] = mad_v
        thresh[support] = t_v
        mzs[support] = 0.67448975 * np.abs(arr[support] - med) / np.maximum(mad_v, EPS)

    signed_res = arr - local_med
    abs_res = np.abs(signed_res)
    raw_flag = support & (abs_res > thresh)
    flagged = _directional_flag(signed_res, raw_flag, p.direction, p.vertical_convention)
    return {
        "flagged": flagged,
        "insufficient": insufficient,
        "fit_failed": np.zeros_like(valid, dtype=bool),
        "local_surface": local_med,
        "mad": mad,
        "score": mzs,
        "threshold": thresh,
        "residual": abs_res,
    }


def _solve_plane_ols_batch(
    c_sup: np.ndarray,
    v_sup: np.ndarray,
    x_m: np.ndarray,
    y_m: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """
    Solve Z = a*X + b*Y + c for M pixels in closed form (3x3 normal equations)
    with determinant rank-deficiency check.
    c_sup: (N_nbrs, M), v_sup: (N_nbrs, M).
    Returns (a, b, c, fit_ok).
    """
    m = c_sup.shape[1]
    w = v_sup.astype(np.float64)
    z0 = np.where(v_sup, c_sup, 0.0)

    x1 = x_m[:, None] * w
    y1 = y_m[:, None] * w

    s_xx = np.sum(x1 * x_m[:, None], axis=0)
    s_yy = np.sum(y1 * y_m[:, None], axis=0)
    s_xy = np.sum(x1 * y_m[:, None], axis=0)
    s_x = np.sum(x1, axis=0)
    s_y = np.sum(y1, axis=0)
    s_1 = np.sum(w, axis=0)

    s_xz = np.sum(x1 * z0, axis=0)
    s_yz = np.sum(y1 * z0, axis=0)
    s_z = np.sum(w * z0, axis=0)

    A = np.zeros((m, 3, 3), dtype=np.float64)
    A[:, 0, 0] = s_xx
    A[:, 0, 1] = s_xy
    A[:, 0, 2] = s_x
    A[:, 1, 0] = s_xy
    A[:, 1, 1] = s_yy
    A[:, 1, 2] = s_y
    A[:, 2, 0] = s_x
    A[:, 2, 1] = s_y
    A[:, 2, 2] = s_1

    rhs = np.stack([s_xz, s_yz, s_z], axis=1)
    dets = np.linalg.det(A)
    fit_ok = (s_1 >= 3.0) & (np.abs(dets) > 1e-8)

    a = np.full(m, np.nan, dtype=np.float64)
    b = np.full(m, np.nan, dtype=np.float64)
    c = np.full(m, np.nan, dtype=np.float64)
    if np.any(fit_ok):
        beta = np.linalg.solve(A[fit_ok], rhs[fit_ok, :, None])[..., 0]
        a[fit_ok] = beta[:, 0]
        b[fit_ok] = beta[:, 1]
        c[fit_ok] = beta[:, 2]
    return a, b, c, fit_ok


def _solve_plane_huber_irls_batch(
    c_sup: np.ndarray,
    v_sup: np.ndarray,
    x_m: np.ndarray,
    y_m: np.ndarray,
    delta: float = 1.345,
    max_iter: int = 20,
    tol: float = 1e-5,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """
    Vectorized IRLS Huber plane fitting across M pixels simultaneously.
    Returns (a, b, c, ej_residuals, fit_ok).
    """
    n_nbrs, m = c_sup.shape
    a, b, c, fit_ok = _solve_plane_ols_batch(c_sup, v_sup, x_m, y_m)
    if not np.any(fit_ok):
        return a, b, c, np.full_like(c_sup, np.nan), fit_ok

    # Work only on initially rank-valid pixels
    idx_ok = np.where(fit_ok)[0]
    c_w = c_sup[:, idx_ok]
    v_w = v_sup[:, idx_ok]
    z0 = np.where(v_w, c_w, 0.0)
    a_w, b_w, c0_w = a[idx_ok].copy(), b[idx_ok].copy(), c[idx_ok].copy()

    x2 = x_m[:, None]
    y2 = y_m[:, None]
    conv_ok = np.ones(len(idx_ok), dtype=bool)

    for _ in range(max_iter):
        z_hat = a_w[None, :] * x2 + b_w[None, :] * y2 + c0_w[None, :]
        ej = np.where(v_w, c_w - z_hat, np.nan)
        all_v = np.all(v_w, axis=0)
        med_e = np.empty(len(idx_ok), dtype=np.float64)
        mad_e = np.empty(len(idx_ok), dtype=np.float64)
        if np.any(all_v):
            ej_full = ej[:, all_v]
            m_f = np.median(ej_full, axis=0)
            med_e[all_v] = m_f
            mad_e[all_v] = np.median(np.abs(ej_full - m_f[None, :]), axis=0)
        if np.any(~all_v):
            ej_part = ej[:, ~all_v]
            m_p = np.nanmedian(ej_part, axis=0)
            med_e[~all_v] = m_p
            mad_e[~all_v] = np.nanmedian(np.abs(ej_part - m_p[None, :]), axis=0)
        s = np.maximum(1.4826 * mad_e, EPS)
        u = np.abs(ej) / s[None, :]
        w_ir = np.where(v_w, np.where(u <= delta, 1.0, delta / np.maximum(u, EPS)), 0.0)

        xw = x2 * w_ir
        yw = y2 * w_ir
        A = np.zeros((len(idx_ok), 3, 3), dtype=np.float64)
        A[:, 0, 0] = np.sum(xw * x2, axis=0)
        A[:, 0, 1] = np.sum(xw * y2, axis=0)
        A[:, 0, 2] = np.sum(xw, axis=0)
        A[:, 1, 0] = A[:, 0, 1]
        A[:, 1, 1] = np.sum(yw * y2, axis=0)
        A[:, 1, 2] = np.sum(yw, axis=0)
        A[:, 2, 0] = A[:, 0, 2]
        A[:, 2, 1] = A[:, 1, 2]
        A[:, 2, 2] = np.sum(w_ir, axis=0)

        rhs = np.stack([
            np.sum(xw * z0, axis=0),
            np.sum(yw * z0, axis=0),
            np.sum(w_ir * z0, axis=0),
        ], axis=1)

        dets = np.linalg.det(A)
        step_ok = np.abs(dets) > 1e-8
        conv_ok &= step_ok
        if not np.any(step_ok):
            break

        beta_new = np.linalg.solve(A[step_ok], rhs[step_ok, :, None])[..., 0]
        diff = np.max(np.abs(beta_new - np.stack([a_w[step_ok], b_w[step_ok], c0_w[step_ok]], axis=1)), axis=1)
        a_w[step_ok] = beta_new[:, 0]
        b_w[step_ok] = beta_new[:, 1]
        c0_w[step_ok] = beta_new[:, 2]
        if np.all(diff < tol):
            break

    a[idx_ok] = np.where(conv_ok, a_w, np.nan)
    b[idx_ok] = np.where(conv_ok, b_w, np.nan)
    c[idx_ok] = np.where(conv_ok, c0_w, np.nan)
    fit_ok[idx_ok] = conv_ok

    ej_all = np.full_like(c_sup, np.nan, dtype=np.float64)
    z_hat_fin = a_w[None, :] * x2 + b_w[None, :] * y2 + c0_w[None, :]
    ej_fin = np.where(v_w, c_w - z_hat_fin, np.nan)
    ej_fin[:, ~conv_ok] = np.nan
    ej_all[:, idx_ok] = ej_fin
    return a, b, c, ej_all, fit_ok


def _run_f06_plane_ols(arr: np.ndarray, valid: np.ndarray, dx: float, dy: float, p: DetectorParams) -> Dict[str, np.ndarray]:
    d_rows, d_cols, x_m, y_m, _, _, _, _ = build_window_offsets(p.neighborhood, dx, dy, include_center=False)
    cube, v_cube = _extract_neighbour_cube(arr, valid, d_rows, d_cols)
    n_valid = np.sum(v_cube, axis=0)
    min_req = max(4, int(np.ceil(len(d_rows) * (p.neighborhood.min_valid_pct / 100.0))))
    support = valid & (n_valid >= min_req)
    insufficient = valid & (~support)

    z_hat = np.full_like(arr, np.nan, dtype=np.float64)
    plane_slope = np.full_like(arr, np.nan, dtype=np.float64)
    perp_dist = np.full_like(arr, np.nan, dtype=np.float64)
    fit_failed = np.zeros_like(valid, dtype=bool)

    if np.any(support):
        a, b, c, fit_ok = _solve_plane_ols_batch(cube[:, support], v_cube[:, support], x_m, y_m)
        sup_idx = np.where(support)
        z_hat[sup_idx] = c
        plane_slope[sup_idx] = np.degrees(np.arctan(np.hypot(a, b)))
        perp_dist[sup_idx] = np.abs(arr[sup_idx] - c) / np.sqrt(a * a + b * b + 1.0)
        ff = np.zeros(np.sum(support), dtype=bool)
        ff[~fit_ok] = True
        fit_failed[sup_idx] = ff

    signed_res = arr - z_hat
    abs_res = np.abs(signed_res)
    eval_res = perp_dist if p.plane_residual_mode == "perpendicular" else abs_res
    raw_flag = support & (~fit_failed) & np.isfinite(eval_res) & (eval_res > float(p.threshold_m))
    flagged = _directional_flag(signed_res, raw_flag, p.direction, p.vertical_convention)
    return {
        "flagged": flagged,
        "insufficient": insufficient,
        "fit_failed": fit_failed,
        "local_surface": z_hat,
        "residual": abs_res,
        "perp_distance": perp_dist,
        "slope": plane_slope,
    }


def _run_f07_huber_plane(arr: np.ndarray, valid: np.ndarray, dx: float, dy: float, p: DetectorParams) -> Dict[str, np.ndarray]:
    d_rows, d_cols, x_m, y_m, _, _, _, _ = build_window_offsets(p.neighborhood, dx, dy, include_center=False)
    cube, v_cube = _extract_neighbour_cube(arr, valid, d_rows, d_cols)
    n_valid = np.sum(v_cube, axis=0)
    min_req = max(4, int(np.ceil(len(d_rows) * (p.neighborhood.min_valid_pct / 100.0))))
    support = valid & (n_valid >= min_req)
    insufficient = valid & (~support)

    z_hat = np.full_like(arr, np.nan, dtype=np.float64)
    fit_failed = np.zeros_like(valid, dtype=bool)

    if np.any(support):
        _, _, c, _, fit_ok = _solve_plane_huber_irls_batch(
            cube[:, support], v_cube[:, support], x_m, y_m,
            delta=p.huber_delta, max_iter=p.huber_max_iter, tol=p.huber_tol,
        )
        sup_idx = np.where(support)
        z_hat[sup_idx] = c
        ff = np.zeros(np.sum(support), dtype=bool)
        ff[~fit_ok] = True
        fit_failed[sup_idx] = ff

    signed_res = arr - z_hat
    abs_res = np.abs(signed_res)
    raw_flag = support & (~fit_failed) & np.isfinite(abs_res) & (abs_res > float(p.threshold_m))
    flagged = _directional_flag(signed_res, raw_flag, p.direction, p.vertical_convention)
    return {
        "flagged": flagged,
        "insufficient": insufficient,
        "fit_failed": fit_failed,
        "local_surface": z_hat,
        "residual": abs_res,
    }


def _run_f08_robust_residual_mad(arr: np.ndarray, valid: np.ndarray, dx: float, dy: float, p: DetectorParams) -> Dict[str, np.ndarray]:
    d_rows, d_cols, x_m, y_m, _, _, _, _ = build_window_offsets(p.neighborhood, dx, dy, include_center=False)
    cube, v_cube = _extract_neighbour_cube(arr, valid, d_rows, d_cols)
    n_valid = np.sum(v_cube, axis=0)
    min_req = max(5, int(np.ceil(len(d_rows) * (p.neighborhood.min_valid_pct / 100.0))))
    support = valid & (n_valid >= min_req)
    insufficient = valid & (~support)

    z_hat = np.full_like(arr, np.nan, dtype=np.float64)
    res_mad = np.full_like(arr, np.nan, dtype=np.float64)
    thresh = np.full_like(arr, np.nan, dtype=np.float64)
    score = np.full_like(arr, np.nan, dtype=np.float64)
    signed_res = np.full_like(arr, np.nan, dtype=np.float64)
    fit_failed = np.zeros_like(valid, dtype=bool)

    if np.any(support):
        _, _, c, ej_all, fit_ok = _solve_plane_huber_irls_batch(
            cube[:, support], v_cube[:, support], x_m, y_m,
            delta=p.huber_delta, max_iter=p.huber_max_iter, tol=p.huber_tol,
        )
        me = np.nanmedian(ej_all, axis=0)
        made = np.nanmedian(np.abs(ej_all - me[None, :]), axis=0)
        sigma_r = 1.4826 * made
        t_v = np.maximum(float(p.t_min_m), float(p.k_multiplier) * sigma_r)
        if p.enable_depth_tolerance:
            t_depth = float(p.depth_alpha_m) + float(p.depth_beta) * np.abs(arr[support])
            t_v = np.maximum(t_v, t_depth)

        sup_idx = np.where(support)
        z_hat[sup_idx] = c
        res_mad[sup_idx] = made
        thresh[sup_idx] = t_v
        sr = (arr[sup_idx] - c) - me
        signed_res[sup_idx] = sr
        score[sup_idx] = np.abs(sr) / np.maximum(t_v, EPS)
        ff = np.zeros(np.sum(support), dtype=bool)
        ff[~fit_ok] = True
        fit_failed[sup_idx] = ff

    abs_res = np.abs(signed_res)
    raw_flag = support & (~fit_failed) & np.isfinite(abs_res) & (abs_res > thresh)
    flagged = _directional_flag(signed_res, raw_flag, p.direction, p.vertical_convention)
    return {
        "flagged": flagged,
        "insufficient": insufficient,
        "fit_failed": fit_failed,
        "local_surface": z_hat,
        "residual": abs_res,
        "mad": res_mad,
        "threshold": thresh,
        "score": score,
    }


def _run_f09_multiscale(arr: np.ndarray, valid: np.ndarray, dx: float, dy: float, p: DetectorParams) -> Dict[str, np.ndarray]:
    scale_flags = []
    scale_eval = []
    scale_details = {}
    for w_sz in p.multiscale_windows:
        nb = NeighborhoodConfig(
            window_size=int(w_sz),
            geometry=p.neighborhood.geometry,
            search_radius_m=0.0,
            weighting=p.neighborhood.weighting,
            gaussian_sigma_m=p.neighborhood.gaussian_sigma_m,
            idw_power=p.neighborhood.idw_power,
            min_valid_pct=p.neighborhood.min_valid_pct,
        )
        sub_p = DetectorParams(
            method_id=p.multiscale_base,
            neighborhood=nb,
            vertical_convention=p.vertical_convention,
            direction=p.direction,
            threshold_m=p.threshold_m,
            k_multiplier=p.k_multiplier,
            t_min_m=p.t_min_m,
            huber_delta=p.huber_delta,
            huber_max_iter=p.huber_max_iter,
            huber_tol=p.huber_tol,
            enable_depth_tolerance=p.enable_depth_tolerance,
            depth_alpha_m=p.depth_alpha_m,
            depth_beta=p.depth_beta,
        )
        res = run_detector_on_array(arr, valid, dx, dy, sub_p)
        evaluable = valid & (~res["insufficient"]) & (~res["fit_failed"])
        scale_flags.append(res["flagged"] & evaluable)
        scale_eval.append(evaluable)
        scale_details[f"W{w_sz}"] = res["flagged"] & evaluable

    votes = np.sum(np.stack(scale_flags, axis=0), axis=0).astype(np.float64)
    n_val_scales = np.sum(np.stack(scale_eval, axis=0), axis=0)
    support = valid & (n_val_scales >= int(p.multiscale_min_valid_scales))
    insufficient = valid & (~support)

    agreement = np.full_like(arr, np.nan, dtype=np.float64)
    agreement[support] = votes[support] / n_val_scales[support]

    if p.multiscale_strategy == "any":
        flagged = support & (votes >= 1.0)
    elif p.multiscale_strategy == "all":
        flagged = support & (votes == n_val_scales)
    elif p.multiscale_strategy == "custom":
        flagged = support & (agreement >= float(p.multiscale_tau))
    else:  # majority
        flagged = support & (votes > (n_val_scales / 2.0))

    return {
        "flagged": flagged,
        "insufficient": insufficient,
        "fit_failed": np.zeros_like(valid, dtype=bool),
        "agreement": agreement,
        "scale_masks": scale_details,
    }


def _run_f10_consensus(arr: np.ndarray, valid: np.ndarray, dx: float, dy: float, p: DetectorParams) -> Dict[str, np.ndarray]:
    method_flags = []
    method_eval = []
    weights = []
    indiv_masks = {}

    for m_id in p.consensus_methods:
        sub_p = DetectorParams(**{**p.__dict__, "method_id": m_id})
        res = run_detector_on_array(arr, valid, dx, dy, sub_p)
        evaluable = valid & (~res["insufficient"]) & (~res["fit_failed"])
        f_m = res["flagged"] & evaluable
        method_flags.append(f_m)
        method_eval.append(evaluable)
        indiv_masks[m_id] = f_m
        w_m = float(p.consensus_weights.get(m_id, 1.0)) if p.consensus_weights else 1.0
        weights.append(max(w_m, 0.0))

    flags_3d = np.stack(method_flags, axis=0)
    eval_3d = np.stack(method_eval, axis=0)
    votes = np.sum(flags_3d, axis=0).astype(np.float64)
    m_valid = np.sum(eval_3d, axis=0)
    support = valid & (m_valid >= 1)
    insufficient = valid & (~support)

    w_arr = np.asarray(weights, dtype=np.float64)[:, None, None]
    w_valid_sum = np.sum(w_arr * eval_3d, axis=0)
    w_vote_sum = np.sum(w_arr * flags_3d, axis=0)

    agreement = np.full_like(arr, np.nan, dtype=np.float64)
    if p.consensus_strategy == "weighted":
        ok_w = support & (w_valid_sum > EPS)
        agreement[ok_w] = w_vote_sum[ok_w] / w_valid_sum[ok_w]
        flagged = ok_w & (agreement >= float(p.consensus_tau))
    else:
        agreement[support] = votes[support] / m_valid[support]
        if p.consensus_strategy == "or":
            flagged = support & (votes >= 1.0)
        elif p.consensus_strategy == "and":
            flagged = support & (votes == m_valid)
        else:  # majority
            flagged = support & (votes > (m_valid / 2.0))

    return {
        "flagged": flagged,
        "insufficient": insufficient,
        "fit_failed": np.zeros_like(valid, dtype=bool),
        "vote_count": votes,
        "valid_method_count": m_valid.astype(np.float64),
        "agreement": agreement,
        "method_masks": indiv_masks,
    }


def _run_f11_median_smooth(arr: np.ndarray, valid: np.ndarray, dx: float, dy: float, p: DetectorParams) -> Dict[str, np.ndarray]:
    nb = NeighborhoodConfig(window_size=int(p.f11_window), geometry="square", min_valid_pct=0.0)
    d_rows, d_cols, _, _, _, _, _, _ = build_window_offsets(nb, dx, dy, include_center=True)
    cube, _ = _extract_neighbour_cube(arr, valid, d_rows, d_cols)
    smoothed = np.full_like(arr, np.nan, dtype=np.float64)
    if np.any(valid):
        smoothed[valid] = np.nanmedian(cube[:, valid], axis=0)
    return {
        "flagged": np.zeros_like(valid, dtype=bool),
        "insufficient": np.zeros_like(valid, dtype=bool),
        "fit_failed": np.zeros_like(valid, dtype=bool),
        "smoothed": smoothed,
    }


def run_detector_on_array(
    arr: np.ndarray,
    valid: np.ndarray,
    dx: float,
    dy: float,
    params: DetectorParams,
) -> Dict[str, np.ndarray]:
    """Dispatch single-tile/array outlier detection for F01-F11."""
    arr64 = np.asarray(arr, dtype=np.float64)
    m = params.method_id
    if m == "F01":
        return _run_f01_slope(arr64, valid, dx, dy, params)
    if m == "F02":
        return _run_f02_mean(arr64, valid, dx, dy, params)
    if m == "F03":
        return _run_f03_median(arr64, valid, dx, dy, params)
    if m == "F04":
        return _run_f04_zscore(arr64, valid, dx, dy, params)
    if m == "F05":
        return _run_f05_mad(arr64, valid, dx, dy, params)
    if m == "F06":
        return _run_f06_plane_ols(arr64, valid, dx, dy, params)
    if m == "F07":
        return _run_f07_huber_plane(arr64, valid, dx, dy, params)
    if m == "F08":
        return _run_f08_robust_residual_mad(arr64, valid, dx, dy, params)
    if m == "F09":
        return _run_f09_multiscale(arr64, valid, dx, dy, params)
    if m == "F10":
        return _run_f10_consensus(arr64, valid, dx, dy, params)
    if m == "F11":
        return _run_f11_median_smooth(arr64, valid, dx, dy, params)
    raise ValueError(f"Unknown filtering method ID: {m}")


def detect_outliers_tiled(
    arr: np.ndarray,
    valid: np.ndarray,
    dx: float,
    dy: float,
    params: DetectorParams,
    tile_size: int = 512,
    progress_cb=None,
    cancel_cb=None,
) -> Dict[str, np.ndarray]:
    """
    Tile-based execution with exact halo padding so tiled and non-tiled outputs
    are numerically identical with zero boundary artefacts.
    """
    h, w = arr.shape
    max_w = int(params.neighborhood.window_size)
    if params.method_id == "F09":
        max_w = max(max_w, max(params.multiscale_windows))
    elif params.method_id == "F11":
        max_w = int(params.f11_window)
    halo = max(2, max_w // 2 + 1)

    if h <= tile_size and w <= tile_size:
        return run_detector_on_array(arr, valid, dx, dy, params)

    out_bool_keys = ("flagged", "insufficient", "fit_failed")
    out: Dict[str, np.ndarray] = {}

    r_starts = list(range(0, h, tile_size))
    c_starts = list(range(0, w, tile_size))
    total_tiles = len(r_starts) * len(c_starts)
    done = 0

    for r0 in r_starts:
        r1 = min(h, r0 + tile_size)
        hr0 = max(0, r0 - halo)
        hr1 = min(h, r1 + halo)
        for c0 in c_starts:
            if cancel_cb and cancel_cb():
                raise InterruptedError("Cancelled by user.")
            c1 = min(w, c0 + tile_size)
            if not np.any(valid[r0:r1, c0:c1]):
                done += 1
                if progress_cb:
                    progress_cb(int(100 * done / total_tiles))
                continue
            hc0 = max(0, c0 - halo)
            hc1 = min(w, c1 + halo)

            sub_res = run_detector_on_array(arr[hr0:hr1, hc0:hc1], valid[hr0:hr1, hc0:hc1], dx, dy, params)
            ir0, ir1 = r0 - hr0, r1 - hr0
            ic0, ic1 = c0 - hc0, c1 - hc0

            for k, v in sub_res.items():
                if isinstance(v, dict):
                    continue
                if k not in out:
                    dtype = bool if k in out_bool_keys else np.float64
                    fill = False if dtype is bool else np.nan
                    out[k] = np.full((h, w), fill, dtype=dtype)
                out[k][r0:r1, c0:c1] = v[ir0:ir1, ic0:ic1]

            done += 1
            if progress_cb:
                progress_cb(int(100 * done / total_tiles))

    return out
