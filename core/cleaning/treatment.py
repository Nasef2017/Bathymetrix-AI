"""
Outlier treatment (Mode A Flag Only, Mode B Remove, Mode C Selective Reconstruction),
sequential slope filtering, iterative cleaning, and QC classification (classes 0..7).
"""
from typing import Dict, Optional, Tuple
import numpy as np
from .neighborhood import NeighborhoodConfig, build_window_offsets
from .detectors import (
    DetectorParams,
    detect_outliers_tiled,
    _extract_neighbour_cube,
    _solve_plane_ols_batch,
    _solve_plane_huber_irls_batch,
)

TREATMENT_MODES = ["Flag Only", "Remove Outliers", "Selective Reconstruction"]
RECONSTRUCTION_METHODS = ["Local Median", "Local Mean", "Ordinary Local Plane", "Robust Local Plane"]


def _reconstruct_flagged_cells(
    arr: np.ndarray,
    valid_orig: np.ndarray,
    flagged: np.ndarray,
    dx: float,
    dy: float,
    nb: NeighborhoodConfig,
    recon_method: str,
    huber_delta: float = 1.345,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    Reconstruct ONLY flagged cells using ONLY accepted (valid_orig & ~flagged) neighbours.
    Never modifies accepted cells or original NoData/land cells.
    Returns (reconstructed_values, recon_success_mask, recon_fail_mask).
    """
    out = arr.copy()
    accepted = valid_orig & (~flagged)
    recon_ok = np.zeros_like(flagged, dtype=bool)
    recon_fail = np.zeros_like(flagged, dtype=bool)

    if not np.any(flagged):
        return out, recon_ok, recon_fail

    d_rows, d_cols, x_m, y_m, _, weights, _, _ = build_window_offsets(nb, dx, dy, include_center=False)
    cube, v_cube = _extract_neighbour_cube(arr, accepted, d_rows, d_cols)
    n_acc = np.sum(v_cube, axis=0)

    min_req = 4 if "Plane" in recon_method else 3
    min_req = max(min_req, int(np.ceil(len(d_rows) * (nb.min_valid_pct / 100.0))))
    can_try = flagged & (n_acc >= min_req)
    recon_fail = flagged & (~can_try)

    if np.any(can_try):
        c_try = cube[:, can_try]
        v_try = v_cube[:, can_try]
        try_idx = np.where(can_try)
        z_est = np.full(len(try_idx[0]), np.nan, dtype=np.float64)

        if recon_method == "Local Median":
            z_est = np.nanmedian(c_try, axis=0)
            ok = np.isfinite(z_est)
        elif recon_method == "Local Mean":
            w_3d = weights[:, None] * v_try
            ws = np.sum(w_3d, axis=0)
            ok = ws > 1e-9
            z_est[ok] = np.nansum(np.where(v_try, c_try * w_3d, 0.0), axis=0)[ok] / ws[ok]
        elif recon_method == "Ordinary Local Plane":
            _, _, c_val, ok = _solve_plane_ols_batch(c_try, v_try, x_m, y_m)
            z_est = c_val
        else:  # Robust Local Plane
            _, _, c_val, _, ok = _solve_plane_huber_irls_batch(c_try, v_try, x_m, y_m, delta=huber_delta)
            z_est = c_val

        ok &= np.isfinite(z_est)
        r_rows, r_cols = try_idx[0][ok], try_idx[1][ok]
        f_rows, f_cols = try_idx[0][~ok], try_idx[1][~ok]
        out[r_rows, r_cols] = z_est[ok]
        recon_ok[r_rows, r_cols] = True
        recon_fail[f_rows, f_cols] = True

    out[recon_fail] = np.nan
    return out, recon_ok, recon_fail


def apply_treatment_and_slope(
    arr: np.ndarray,
    valid_orig: np.ndarray,
    protect_mask: np.ndarray,
    dx: float,
    dy: float,
    params: DetectorParams,
    treatment_mode: str = "Remove Outliers",
    recon_method: str = "Local Median",
    apply_post_slope: bool = False,
    post_slope_max_deg: float = 35.0,
    post_slope_estimator: str = "horn",
    iterative: bool = False,
    max_iters: int = 3,
    stop_frac: float = 0.001,
    max_cum_reject_pct: float = 30.0,
    tile_size: int = 512,
    progress_cb=None,
    cancel_cb=None,
) -> Dict[str, np.ndarray]:
    """
    Executes single-pass or iterative detection, applies treatment (Mode A/B/C),
    optionally applies sequential slope filtering, and builds QC class raster (0..7).
    """
    arr64 = np.asarray(arr, dtype=np.float64)
    n_init = int(np.sum(valid_orig))

    # F11 Conventional Median Smoothing is handled separately from selective outlier detection
    if params.method_id == "F11":
        det = detect_outliers_tiled(arr64, valid_orig, dx, dy, params, tile_size=tile_size, progress_cb=progress_cb, cancel_cb=cancel_cb)
        smoothed = det["smoothed"]
        out_arr = np.where(valid_orig, np.where(protect_mask, arr64, smoothed), np.nan)
        qc = np.zeros_like(arr64, dtype=np.int16)
        qc[valid_orig] = 1
        return {
            "cleaned": out_arr,
            "qc_class": qc,
            "outlier_mask": np.zeros_like(valid_orig, dtype=bool),
            "slope_mask": np.zeros_like(valid_orig, dtype=bool),
            "recon_mask": np.zeros_like(valid_orig, dtype=bool),
            "insufficient_mask": np.zeros_like(valid_orig, dtype=bool),
            "fit_failed_mask": np.zeros_like(valid_orig, dtype=bool),
            "difference": np.where(valid_orig & np.isfinite(out_arr), out_arr - arr64, np.nan),
            "det_diagnostics": det,
            "iterations_run": 1,
            "safety_warning": "",
        }

    cur_arr = arr64.copy()
    cur_valid = valid_orig.copy()
    cum_flagged = np.zeros_like(valid_orig, dtype=bool)
    cum_recon = np.zeros_like(valid_orig, dtype=bool)
    cum_insufficient = np.zeros_like(valid_orig, dtype=bool)
    cum_fit_failed = np.zeros_like(valid_orig, dtype=bool)
    first_diag: Dict[str, np.ndarray] = {}
    safety_warning = ""
    iters_run = 0

    n_loops = int(max_iters) if (iterative and treatment_mode != "Flag Only") else 1
    for it in range(n_loops):
        iters_run = it + 1
        det = detect_outliers_tiled(
            cur_arr, cur_valid, dx, dy, params,
            tile_size=tile_size, progress_cb=progress_cb, cancel_cb=cancel_cb,
        )
        if it == 0:
            first_diag = det

        new_flag = det["flagged"] & cur_valid & (~protect_mask)
        cum_insufficient |= det["insufficient"]
        cum_fit_failed |= det["fit_failed"]
        cum_flagged |= new_flag

        if treatment_mode == "Remove Outliers":
            cur_valid[new_flag] = False
            cur_arr[new_flag] = np.nan
        elif treatment_mode == "Selective Reconstruction":
            cur_arr, r_ok, r_fail = _reconstruct_flagged_cells(
                cur_arr, cur_valid, new_flag, dx, dy, params.neighborhood, recon_method, params.huber_delta
            )
            cum_recon |= r_ok
            cur_valid[r_fail] = False
            cur_arr[r_fail] = np.nan

        if n_init > 0:
            qt = float(np.sum(new_flag)) / float(n_init)
            cum_pct = 100.0 * float(np.sum(cum_flagged)) / float(n_init)
            if cum_pct > float(max_cum_reject_pct):
                safety_warning = (
                    f"Cumulative rejection ({cum_pct:.2f}%) exceeded safety limit ({max_cum_reject_pct:.1f}%)."
                )
                break
            if qt < float(stop_frac):
                break

    if treatment_mode == "Flag Only":
        out_arr = np.where(valid_orig, arr64, np.nan)
    else:
        out_arr = np.where(cur_valid, cur_arr, np.nan)

    # Optional sequential slope filter (only if method_id != F01; F01 is already slope)
    slope_mask = np.zeros_like(valid_orig, dtype=bool)
    slope_raster = first_diag.get("slope", None)
    if apply_post_slope and params.method_id != "F01":
        slope_p = DetectorParams(
            method_id="F01",
            neighborhood=params.neighborhood,
            slope_max_deg=post_slope_max_deg,
            slope_estimator=post_slope_estimator,
        )
        valid_for_slope = np.isfinite(out_arr) & valid_orig
        s_det = detect_outliers_tiled(
            np.where(valid_for_slope, out_arr, np.nan),
            valid_for_slope, dx, dy, slope_p, tile_size=tile_size, cancel_cb=cancel_cb,
        )
        slope_raster = s_det.get("slope")
        slope_mask = s_det["flagged"] & (~protect_mask)
        if treatment_mode != "Flag Only":
            out_arr[slope_mask] = np.nan

    # Categorical QC Raster (0..7)
    # 0=NoData/land, 1=Accepted, 2=Spatial outlier, 3=Slope rejected,
    # 4=Reconstructed, 5=Insufficient support, 6=Fitting failure, 7=Both spatial & slope
    qc = np.zeros_like(arr64, dtype=np.int16)
    qc[valid_orig] = 1
    qc[valid_orig & cum_insufficient] = 5
    qc[valid_orig & cum_fit_failed] = 6

    spatial_only = cum_flagged & (~slope_mask)
    slope_only = slope_mask & (~cum_flagged)
    both_rej = cum_flagged & slope_mask

    qc[valid_orig & spatial_only] = 2
    qc[valid_orig & slope_only] = 3
    qc[valid_orig & both_rej] = 7
    if treatment_mode == "Selective Reconstruction":
        qc[valid_orig & cum_recon & (~slope_mask)] = 4

    diff = np.full_like(arr64, np.nan, dtype=np.float64)
    common = valid_orig & np.isfinite(out_arr)
    diff[common] = out_arr[common] - arr64[common]

    if slope_raster is not None:
        first_diag["slope"] = slope_raster

    return {
        "cleaned": out_arr,
        "qc_class": qc,
        "outlier_mask": cum_flagged,
        "slope_mask": slope_mask,
        "recon_mask": cum_recon,
        "insufficient_mask": cum_insufficient,
        "fit_failed_mask": cum_fit_failed,
        "difference": diff,
        "det_diagnostics": first_diag,
        "iterations_run": iters_run,
        "safety_warning": safety_warning,
    }
