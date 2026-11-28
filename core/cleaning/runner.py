"""
End-to-end raster runner: mandatory naming, metric CRS handling, Float32 compressed
GeoTIFF export, overwrite protection, and summary statistics CSV generation.
"""
import os
import time
from dataclasses import dataclass, field, asdict
from typing import Dict, List, Optional
import numpy as np
import pandas as pd
import rasterio
from rasterio.warp import calculate_default_transform, reproject, Resampling

from .neighborhood import NeighborhoodConfig, compute_valid_mask, apply_protection_mask
from .detectors import DetectorParams, METHOD_REGISTRY, detect_outliers_tiled
from .treatment import apply_treatment_and_slope


def _treatment_suffix(mode: str) -> str:
    if mode == "Flag Only":
        return "FlagOnly"
    if mode == "Selective Reconstruction":
        return "Reconstructed"
    return "Remove"


def _fmt_num(val: float) -> str:
    s = f"{val:g}"
    return s.replace(".", "p")


def build_output_stem(
    prefix: str,
    p: DetectorParams,
    treatment_mode: str,
    apply_post_slope: bool,
    post_slope_max_deg: float,
) -> str:
    w = int(p.neighborhood.window_size)
    m = p.method_id
    if m == "F01":
        tag = f"F01_Slope{_fmt_num(p.slope_max_deg)}deg"
    elif m == "F02":
        tag = f"F02_LocalMean_W{w}_T{_fmt_num(p.threshold_m)}m"
    elif m == "F03":
        tag = f"F03_LocalMedian_W{w}_T{_fmt_num(p.threshold_m)}m"
    elif m == "F04":
        tag = f"F04_LocalZScore_W{w}_K{_fmt_num(p.zscore_k)}"
    elif m == "F05":
        tag = f"F05_LocalMAD_W{w}_K{_fmt_num(p.k_multiplier)}"
    elif m == "F06":
        tag = f"F06_LocalPlane_W{w}_T{_fmt_num(p.threshold_m)}m"
    elif m == "F07":
        tag = f"F07_HuberPlane_W{w}_T{_fmt_num(p.threshold_m)}m"
    elif m == "F08":
        tag = f"F08_RobustResidualMAD_W{w}_K{_fmt_num(p.k_multiplier)}"
    elif m == "F09":
        ws = "_".join([f"W{int(s)}" for s in p.multiscale_windows])
        tag = f"F09_Multiscale_{ws}"
    elif m == "F10":
        strat = p.consensus_strategy.capitalize()
        tag = f"F10_Consensus_{strat}"
    elif m == "F11":
        tag = f"F11_MedianSmooth_W{int(p.f11_window)}"
    else:
        tag = m

    if apply_post_slope and m not in ("F01", "F11"):
        tag = f"{tag}_Slope{_fmt_num(post_slope_max_deg)}deg"

    if m == "F11":
        return f"{prefix}_{tag}"
    return f"{prefix}_{tag}_{_treatment_suffix(treatment_mode)}"


@dataclass
class CleaningRunConfig:
    input_raster: str
    output_dir: str
    output_prefix: str = ""
    methods: List[str] = field(default_factory=lambda: ["F08"])
    base_params: DetectorParams = field(default_factory=DetectorParams)
    treatment_mode: str = "Remove Outliers"
    recon_method: str = "Local Median"
    apply_post_slope: bool = False
    post_slope_max_deg: float = 35.0
    post_slope_estimator: str = "horn"
    iterative: bool = False
    max_iters: int = 3
    stop_frac: float = 0.001
    max_cum_reject_pct: float = 30.0
    save_diagnostics: bool = True
    save_qc_raster: bool = True
    overwrite_existing: bool = False
    tile_size: int = 512
    protect_mask: Optional[np.ndarray] = None
    water_mask: Optional[np.ndarray] = None


def _write_geotiff(path: str, arr: np.ndarray, profile: dict, dtype="float32", nodata=-9999.0):
    prof = profile.copy()
    use_tiled = (int(prof["width"]) >= 256) and (int(prof["height"]) >= 256)
    prof.update(
        driver="GTiff",
        count=1,
        dtype=dtype,
        nodata=nodata,
        compress="deflate",
        tiled=use_tiled,
    )
    if use_tiled:
        prof.update(blockxsize=256, blockysize=256)
    else:
        prof.pop("blockxsize", None)
        prof.pop("blockysize", None)
    if dtype == "float32":
        data = np.where(np.isfinite(arr), arr, nodata).astype(np.float32)
    else:
        data = arr.astype(dtype)
    with rasterio.open(path, "w", **prof) as dst:
        dst.write(data, 1)


def _compute_surface_stats(
    arr_orig: np.ndarray,
    valid_orig: np.ndarray,
    res: Dict[str, np.ndarray],
    dx: float,
    dy: float,
    method_id: str,
    p: DetectorParams,
    treatment_mode: str,
    elapsed_s: float,
    raster_name: str,
) -> dict:
    cleaned = res["cleaned"]
    valid_fin = np.isfinite(cleaned)
    n_init = int(np.sum(valid_orig))
    n_fin = int(np.sum(valid_fin))
    n_flag = int(np.sum(res["outlier_mask"] | res["slope_mask"]))
    n_insuff = int(np.sum(res["insufficient_mask"]))
    n_fail = int(np.sum(res["fit_failed_mask"]))
    n_eval = max(0, n_init - n_insuff - n_fail)
    n_recon = int(np.sum(res["recon_mask"]))
    n_rem = max(0, n_init - n_fin) if treatment_mode != "Flag Only" else 0

    diff = res["difference"]
    common = valid_orig & valid_fin & np.isfinite(diff)
    d_vals = diff[common]

    # Original & filtered slope statistics
    slope_p = DetectorParams(method_id="F01", slope_estimator="horn")
    s_orig = detect_outliers_tiled(arr_orig, valid_orig, dx, dy, slope_p)["slope"]
    s_orig_v = s_orig[np.isfinite(s_orig)]
    s_fin = detect_outliers_tiled(np.where(valid_fin, cleaned, np.nan), valid_fin, dx, dy, slope_p)["slope"]
    s_fin_v = s_fin[np.isfinite(s_fin)]

    return {
        "Input_Raster": raster_name,
        "Method_ID": method_id,
        "Method_Name": METHOD_REGISTRY.get(method_id, method_id),
        "Window_Size": int(p.f11_window if method_id == "F11" else p.neighborhood.window_size),
        "Treatment_Mode": treatment_mode,
        "N_Initial_Valid": n_init,
        "N_Evaluable": n_eval,
        "N_Flagged": n_flag,
        "N_Removed": n_rem,
        "N_Reconstructed": n_recon,
        "N_Insufficient_Support": n_insuff,
        "N_Fitting_Failures": n_fail,
        "Outlier_Pct": round(100.0 * n_flag / max(n_init, 1), 3),
        "Removal_Pct": round(100.0 * n_rem / max(n_init, 1), 3),
        "Coverage_Pct": round(100.0 * n_fin / max(n_init, 1), 3),
        "Reconstructed_Pct": round(100.0 * n_recon / max(n_init, 1), 3),
        "Affected_Area_m2": round(n_rem * abs(dx * dy), 2),
        "Mean_Change_m": round(float(np.mean(d_vals)), 5) if len(d_vals) else 0.0,
        "MAE_Change_m": round(float(np.mean(np.abs(d_vals))), 5) if len(d_vals) else 0.0,
        "RMSE_Change_m": round(float(np.sqrt(np.mean(d_vals ** 2))), 5) if len(d_vals) else 0.0,
        "Max_Abs_Change_m": round(float(np.max(np.abs(d_vals))), 5) if len(d_vals) else 0.0,
        "Median_Change_m": round(float(np.median(d_vals)), 5) if len(d_vals) else 0.0,
        "Median_Abs_Change_m": round(float(np.median(np.abs(d_vals))), 5) if len(d_vals) else 0.0,
        "Orig_Median_Slope_deg": round(float(np.median(s_orig_v)), 3) if len(s_orig_v) else np.nan,
        "Orig_Slope_SD_deg": round(float(np.std(s_orig_v)), 3) if len(s_orig_v) else np.nan,
        "Filtered_Median_Slope_deg": round(float(np.median(s_fin_v)), 3) if len(s_fin_v) else np.nan,
        "Filtered_Slope_SD_deg": round(float(np.std(s_fin_v)), 3) if len(s_fin_v) else np.nan,
        "Processing_Time_s": round(elapsed_s, 3),
    }


def run_surface_cleaning(cfg: CleaningRunConfig, feedback=None) -> dict:
    """
    Execute selected cleaning methods independently on the input GeoTIFF,
    exporting GeoTIFFs, diagnostic rasters, QC class rasters, and summary CSV.
    """
    os.makedirs(cfg.output_dir, exist_ok=True)
    base_name = os.path.splitext(os.path.basename(cfg.input_raster))[0]
    prefix = cfg.output_prefix.strip() if cfg.output_prefix.strip() else base_name

    with rasterio.open(cfg.input_raster) as src:
        raw_arr = src.read(1).astype(np.float64)
        profile = src.profile.copy()
        nodata = src.nodata if src.nodata is not None else -9999.0
        crs = src.crs
        transform = src.transform

    reprojected_msg = ""
    work_arr = raw_arr
    work_profile = profile
    if crs and crs.is_geographic:
        # Project to local UTM metric CRS for accurate metric distances and slopes
        bounds = rasterio.transform.array_bounds(raw_arr.shape[0], raw_arr.shape[1], transform)
        cx = 0.5 * (bounds[0] + bounds[2])
        cy = 0.5 * (bounds[1] + bounds[3])
        zone = int((cx + 180.0) // 6.0) + 1
        epsg = (32600 + zone) if cy >= 0 else (32700 + zone)
        dst_crs = f"EPSG:{epsg}"
        dst_transform, dst_w, dst_h = calculate_default_transform(
            crs, dst_crs, raw_arr.shape[1], raw_arr.shape[0], *bounds
        )
        dst_arr = np.full((dst_h, dst_w), np.nan, dtype=np.float64)
        reproject(
            source=np.where(compute_valid_mask(raw_arr, nodata), raw_arr, np.nan),
            destination=dst_arr,
            src_transform=transform,
            src_crs=crs,
            dst_transform=dst_transform,
            dst_crs=dst_crs,
            src_nodata=np.nan,
            dst_nodata=np.nan,
            resampling=Resampling.bilinear,
        )
        work_arr = dst_arr
        work_profile = profile.copy()
        work_profile.update(crs=dst_crs, transform=dst_transform, width=dst_w, height=dst_h)
        reprojected_msg = f"Geographic input reprojected to {dst_crs} for metric slope/distance calculations."
        if feedback:
            feedback.pushInfo(f"   [CRS] {reprojected_msg}")

    dx = abs(float(work_profile["transform"].a))
    dy = abs(float(work_profile["transform"].e))
    valid_orig = compute_valid_mask(work_arr, nodata if not reprojected_msg else np.nan)
    if cfg.water_mask is not None and cfg.water_mask.shape == work_arr.shape:
        valid_orig &= cfg.water_mask.astype(bool)

    protect_mask = apply_protection_mask(valid_orig, cfg.protect_mask)

    outputs: Dict[str, str] = {}
    summary_rows: List[dict] = []

    total_m = max(len(cfg.methods), 1)
    for m_idx, m_id in enumerate(cfg.methods, start=1):
        if feedback and feedback.isCanceled():
            break
        if feedback:
            feedback.pushInfo(f"▶ [{m_idx}/{total_m}] Running {m_id} ({METHOD_REGISTRY.get(m_id, m_id)})...")
            feedback.setProgress(int(100 * (m_idx - 1) / total_m))
        t0 = time.time()
        p_dict = asdict(cfg.base_params)
        p_dict["neighborhood"] = NeighborhoodConfig(**asdict(cfg.base_params.neighborhood))
        p_dict["method_id"] = m_id
        p = DetectorParams(**p_dict)

        stem = build_output_stem(
            prefix, p, cfg.treatment_mode, cfg.apply_post_slope, cfg.post_slope_max_deg
        )
        main_tif = os.path.join(cfg.output_dir, f"{stem}.tif")
        if os.path.exists(main_tif) and not cfg.overwrite_existing:
            raise FileExistsError(f"Output file already exists (overwrite disabled): {main_tif}")

        res = apply_treatment_and_slope(
            work_arr, valid_orig, protect_mask, dx, dy, p,
            treatment_mode=cfg.treatment_mode,
            recon_method=cfg.recon_method,
            apply_post_slope=cfg.apply_post_slope,
            post_slope_max_deg=cfg.post_slope_max_deg,
            post_slope_estimator=cfg.post_slope_estimator,
            iterative=cfg.iterative,
            max_iters=cfg.max_iters,
            stop_frac=cfg.stop_frac,
            max_cum_reject_pct=cfg.max_cum_reject_pct,
            tile_size=cfg.tile_size,
            cancel_cb=(feedback.isCanceled if feedback else None),
        )
        if res["safety_warning"] and feedback:
            feedback.pushWarning(f"[{m_id}] {res['safety_warning']}")

        _write_geotiff(main_tif, res["cleaned"], work_profile, dtype="float32", nodata=-9999.0)
        outputs[m_id] = main_tif

        if cfg.save_qc_raster:
            qc_tif = os.path.join(cfg.output_dir, f"{stem}_QualityMask.tif")
            _write_geotiff(qc_tif, res["qc_class"], work_profile, dtype="int16", nodata=0)

        if cfg.save_diagnostics:
            _write_geotiff(os.path.join(cfg.output_dir, f"{stem}_OutlierMask.tif"), res["outlier_mask"].astype(np.uint8), work_profile, dtype="uint8", nodata=255)
            _write_geotiff(os.path.join(cfg.output_dir, f"{stem}_Difference.tif"), res["difference"], work_profile, dtype="float32", nodata=-9999.0)
            if cfg.treatment_mode == "Selective Reconstruction":
                _write_geotiff(os.path.join(cfg.output_dir, f"{stem}_ReconstructionMask.tif"), res["recon_mask"].astype(np.uint8), work_profile, dtype="uint8", nodata=255)

            diag = res["det_diagnostics"]
            diag_map = {
                "residual": "_Residual.tif",
                "threshold": "_Threshold.tif",
                "local_surface": "_LocalSurface.tif",
                "agreement": "_ConfidenceAgreement.tif",
                "slope": "_Slope.tif",
            }
            for key, suf in diag_map.items():
                if key in diag and diag[key] is not None:
                    _write_geotiff(os.path.join(cfg.output_dir, f"{stem}{suf}"), diag[key], work_profile, dtype="float32", nodata=-9999.0)

        elapsed_s = time.time() - t0
        if feedback:
            feedback.pushInfo(f"   ✓ {m_id} finished in {elapsed_s:.2f}s")
        row = _compute_surface_stats(
            work_arr, valid_orig, res, dx, dy, m_id, p, cfg.treatment_mode, elapsed_s, base_name
        )
        summary_rows.append(row)

    df_summary = pd.DataFrame(summary_rows)
    csv_path = os.path.join(cfg.output_dir, f"{prefix}_Cleaning_Summary.csv")
    df_summary.to_csv(csv_path, index=False)

    return {
        "outputs": outputs,
        "summary_df": df_summary,
        "summary_csv": csv_path,
        "reprojected_msg": reprojected_msg,
    }
