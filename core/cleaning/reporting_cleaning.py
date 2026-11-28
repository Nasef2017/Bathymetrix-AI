"""
Independent MBES/SBES validation (Scenarios A, B, C + Depth-band tables + Plots)
AND MBES 4-Zone Morphology Stratification (Slope x Texture) + Planted-Outlier
Synthetic Benchmark across the 4 seabed zones.
"""
import os
from typing import Dict, List, Optional, Tuple
import numpy as np
import pandas as pd
import rasterio
from scipy.spatial import cKDTree
from scipy.interpolate import griddata
from scipy.ndimage import generic_filter
from sklearn.metrics import r2_score
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from .neighborhood import NeighborhoodConfig, compute_valid_mask
from .detectors import DetectorParams, METHOD_REGISTRY, detect_outliers_tiled


def calc_validation_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict:
    n = int(len(y_true))
    if n == 0:
        return dict(N=0, R2=np.nan, RMSE=np.nan, MAE=np.nan, Bias=np.nan, wMAPE=np.nan)
    err = y_pred - y_true
    rmse = float(np.sqrt(np.mean(err ** 2)))
    mae = float(np.mean(np.abs(err)))
    bias = float(np.mean(err))
    denom = float(np.sum(np.abs(y_true)))
    wmape = float(100.0 * np.sum(np.abs(err)) / denom) if denom > 1e-9 else np.nan
    r2 = float(r2_score(y_true, y_pred)) if (n >= 2 and np.var(y_true) > 1e-12) else np.nan
    return dict(N=n, R2=r2, RMSE=rmse, MAE=mae, Bias=bias, wMAPE=wmape)


def _sample_raster_xy(raster_path: str, xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
    with rasterio.open(raster_path) as src:
        arr = src.read(1).astype(np.float64)
        nodata = src.nodata if src.nodata is not None else -9999.0
        rows, cols = rasterio.transform.rowcol(src.transform, xs, ys)
        rows = np.asarray(rows)
        cols = np.asarray(cols)
        out = np.full(len(xs), np.nan, dtype=np.float64)
        in_b = (rows >= 0) & (rows < src.height) & (cols >= 0) & (cols < src.width)
        for i in np.where(in_b)[0]:
            v = float(arr[rows[i], cols[i]])
            if np.isfinite(v) and v != nodata and v > -9000.0:
                out[i] = v
        return out


def evaluate_against_reference(
    orig_raster: str,
    filtered_rasters: Dict[str, str],
    ref_xs: np.ndarray,
    ref_ys: np.ndarray,
    ref_zs: np.ndarray,
    out_dir: str,
    depth_bins: Tuple[Tuple[float, float], ...] = ((0, 5), (5, 10), (10, 15), (15, 20), (20, 30)),
    summary_df: Optional[pd.DataFrame] = None,
) -> dict:
    """
    Evaluates Scenario A (Original), Scenario B (Each Filtered Raster), and
    Scenario C (Common Valid Locations across all rasters), plus depth-band tables and plots.
    """
    os.makedirs(out_dir, exist_ok=True)
    orig_pred = _sample_raster_xy(orig_raster, ref_xs, ref_ys)
    orig_valid = np.isfinite(orig_pred) & np.isfinite(ref_zs)

    preds: Dict[str, np.ndarray] = {"Original": orig_pred}
    for m_id, r_path in filtered_rasters.items():
        preds[m_id] = _sample_raster_xy(r_path, ref_xs, ref_ys)

    # Common valid mask across Original + ALL filtered rasters (Scenario C)
    common_mask = orig_valid.copy()
    for arr_p in preds.values():
        common_mask &= np.isfinite(arr_p)

    rows_ab = []
    rows_c = []
    rows_status = []
    rows_depth = []

    cov_lookup = {}
    if summary_df is not None and "Method_ID" in summary_df.columns:
        for _, r in summary_df.iterrows():
            cov_lookup[r["Method_ID"]] = float(r.get("Coverage_Pct", np.nan))

    for label, p_arr in preds.items():
        v_mask = np.isfinite(p_arr) & np.isfinite(ref_zs)
        st_b = calc_validation_metrics(ref_zs[v_mask], p_arr[v_mask])
        scen = "A_Original" if label == "Original" else "B_Filtered_AllValid"
        rows_ab.append({
            "Scenario": scen,
            "Method": label,
            "Coverage_Pct": 100.0 if label == "Original" else cov_lookup.get(label, np.nan),
            **st_b,
        })

        if np.any(common_mask):
            st_c = calc_validation_metrics(ref_zs[common_mask], p_arr[common_mask])
            rows_c.append({"Scenario": "C_Common_Points", "Method": label, **st_c})

        # Accepted vs Rejected locations of the Original raster
        if label != "Original":
            acc_m = orig_valid & v_mask
            rej_m = orig_valid & (~v_mask)
            if np.any(acc_m):
                rows_status.append({"Method": label, "Subset": "Accepted_Orig", **calc_validation_metrics(ref_zs[acc_m], orig_pred[acc_m])})
            if np.any(rej_m):
                rows_status.append({"Method": label, "Subset": "Rejected_Orig", **calc_validation_metrics(ref_zs[rej_m], orig_pred[rej_m])})

        # Depth-band breakdown
        for lo, hi in depth_bins:
            dm = v_mask & (np.abs(ref_zs) >= lo) & (np.abs(ref_zs) < hi)
            if np.any(dm):
                rows_depth.append({"Method": label, "Depth_Band_m": f"{lo}-{hi}", **calc_validation_metrics(ref_zs[dm], p_arr[dm])})

    df_ab = pd.DataFrame(rows_ab)
    df_c = pd.DataFrame(rows_c)
    df_status = pd.DataFrame(rows_status)
    df_depth = pd.DataFrame(rows_depth)

    df_ab.to_csv(os.path.join(out_dir, "Validation_Scenarios_AB.csv"), index=False)
    df_c.to_csv(os.path.join(out_dir, "Validation_Scenario_C_CommonPoints.csv"), index=False)
    df_status.to_csv(os.path.join(out_dir, "Validation_Accepted_vs_Rejected.csv"), index=False)
    df_depth.to_csv(os.path.join(out_dir, "Validation_DepthBand_Breakdown.csv"), index=False)

    # Plots: RMSE Comparison & RMSE vs Coverage
    if len(df_ab) > 0:
        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5.2))
        ax1.bar(df_ab["Method"], df_ab["RMSE"], color="#2166ac", edgecolor="black", alpha=0.85, label="Scenario A/B (All Valid)")
        if len(df_c) > 0:
            x = np.arange(len(df_c))
            ax1.plot(x, df_c["RMSE"], color="#b2182b", marker="o", linewidth=2.0, label="Scenario C (Common Points)")
        ax1.set_ylabel("RMSE (m)", fontweight="bold")
        ax1.set_title("Accuracy Comparison (Original vs Cleaned)", fontweight="bold")
        ax1.tick_params(axis="x", rotation=30)
        ax1.grid(axis="y", linestyle=":", alpha=0.5)
        ax1.legend()

        valid_cov = df_ab.dropna(subset=["Coverage_Pct", "RMSE"])
        if len(valid_cov) > 0:
            ax2.scatter(valid_cov["Coverage_Pct"], valid_cov["RMSE"], s=75, color="#1b9e77", edgecolor="black")
            for _, r in valid_cov.iterrows():
                ax2.annotate(r["Method"], (r["Coverage_Pct"], r["RMSE"]), textcoords="offset points", xytext=(5, 4), fontsize=8.5)
        ax2.set_xlabel("Remaining Raster Coverage (%)", fontweight="bold")
        ax2.set_ylabel("RMSE (m)", fontweight="bold")
        ax2.set_title("RMSE vs. Remaining Coverage Trade-off", fontweight="bold")
        ax2.grid(True, linestyle=":", alpha=0.5)
        plt.tight_layout()
        plt.savefig(os.path.join(out_dir, "Fig_Validation_RMSE_Coverage.png"), dpi=300, bbox_inches="tight")
        plt.close(fig)

    return {
        "df_ab": df_ab,
        "df_c": df_c,
        "df_status": df_status,
        "df_depth": df_depth,
    }


def stratify_mbes_4zones(
    mbes_xs: np.ndarray,
    mbes_ys: np.ndarray,
    mbes_zs: np.ndarray,
    ref_raster_path: str,
    out_dir: str,
) -> dict:
    """
    Grids MBES points onto the reference raster grid, computes Horn Slope and
    Terrain Ruggedness Index (TRI / texture), and stratifies the MBES surface
    into 4 morphological zones (2x2 median split on Slope x Texture):
      1 = Low Slope + Smooth Texture
      2 = Low Slope + Rough Texture
      3 = High Slope + Smooth Texture
      4 = High Slope + Rough Texture
    """
    os.makedirs(out_dir, exist_ok=True)
    with rasterio.open(ref_raster_path) as src:
        h, w = src.height, src.width
        transform = src.transform
        prof = src.profile.copy()
        dx = abs(float(transform.a))
        dy = abs(float(transform.e))

    rows_pts, cols_pts = rasterio.transform.rowcol(transform, mbes_xs, mbes_ys)
    rows_pts, cols_pts = np.asarray(rows_pts), np.asarray(cols_pts)
    r_min = max(0, int(np.min(rows_pts)) - 2)
    r_max = min(h, int(np.max(rows_pts)) + 3)
    c_min = max(0, int(np.min(cols_pts)) - 2)
    c_max = min(w, int(np.max(cols_pts)) + 3)

    rr, cc = np.meshgrid(np.arange(r_min, r_max), np.arange(c_min, c_max), indexing="ij")
    gx, gy = rasterio.transform.xy(transform, rr.ravel(), cc.ravel())
    gx = np.asarray(gx, dtype=np.float64).reshape(rr.shape)
    gy = np.asarray(gy, dtype=np.float64).reshape(rr.shape)

    z_sub = griddata((mbes_xs, mbes_ys), mbes_zs, (gx, gy), method="linear")
    tree = cKDTree(np.column_stack((mbes_xs, mbes_ys)))
    dists, _ = tree.query(np.column_stack((gx.ravel(), gy.ravel())), k=1)
    z_sub[dists.reshape(gx.shape) > (2.0 * max(dx, dy))] = np.nan

    mbes_grid = np.full((h, w), np.nan, dtype=np.float64)
    mbes_grid[r_min:r_max, c_min:c_max] = z_sub
    valid = np.isfinite(mbes_grid)

    # Compute Slope (Horn) and Texture (TRI 3x3)
    slope_det = detect_outliers_tiled(mbes_grid, valid, dx, dy, DetectorParams(method_id="F01", slope_estimator="horn"))
    slope_arr = slope_det["slope"]

    def _tri_fn(win):
        c = win[4]
        if not np.isfinite(c) or np.any(~np.isfinite(win)):
            return np.nan
        return float(np.sqrt(np.sum((win - c) ** 2)))

    tri_arr = generic_filter(np.where(valid, mbes_grid, np.nan), _tri_fn, size=3, mode="constant", cval=np.nan)

    both_ok = valid & np.isfinite(slope_arr) & np.isfinite(tri_arr)
    slope_med = float(np.nanmedian(slope_arr[both_ok]))
    tri_med = float(np.nanmedian(tri_arr[both_ok]))

    zones = np.zeros((h, w), dtype=np.int16)
    low_s = both_ok & (slope_arr <= slope_med)
    high_s = both_ok & (slope_arr > slope_med)
    low_t = both_ok & (tri_arr <= tri_med)
    high_t = both_ok & (tri_arr > tri_med)

    zones[low_s & low_t] = 1
    zones[low_s & high_t] = 2
    zones[high_s & low_t] = 3
    zones[high_s & high_t] = 4

    zone_names = {
        1: "Z1_LowSlope_Smooth",
        2: "Z2_LowSlope_Rough",
        3: "Z3_HighSlope_Smooth",
        4: "Z4_HighSlope_Rough",
    }
    stats_rows = []
    for zid, zname in zone_names.items():
        zm = zones == zid
        stats_rows.append({
            "Zone_ID": zid,
            "Zone_Name": zname,
            "N_Cells": int(np.sum(zm)),
            "Mean_Slope_deg": round(float(np.mean(slope_arr[zm])), 3) if np.any(zm) else np.nan,
            "Mean_TRI_m": round(float(np.mean(tri_arr[zm])), 3) if np.any(zm) else np.nan,
            "Slope_Median_Split_deg": round(slope_med, 3),
            "TRI_Median_Split_m": round(tri_med, 3),
        })
    df_zstats = pd.DataFrame(stats_rows)
    df_zstats.to_csv(os.path.join(out_dir, "MBES_4Zone_Morphology_Stats.csv"), index=False)

    prof_z = prof.copy()
    prof_z.update(count=1, dtype="int16", nodata=0, compress="deflate")
    zones_tif = os.path.join(out_dir, "MBES_4_Morpho_Zones.tif")
    with rasterio.open(zones_tif, "w", **prof_z) as dst:
        dst.write(zones, 1)

    return {
        "mbes_grid": mbes_grid,
        "valid_mask": valid,
        "zones": zones,
        "zone_names": zone_names,
        "zones_tif": zones_tif,
        "df_zone_stats": df_zstats,
        "dx": dx,
        "dy": dy,
    }


def run_mbes_4zone_synthetic_benchmark(
    mbes_info: dict,
    methods: List[str],
    base_params: DetectorParams,
    out_dir: str,
    seed: int = 42,
    outlier_frac_per_zone: float = 0.03,
) -> dict:
    """
    Plants synthetic anomalies (spikes, pits, salt-and-pepper, clustered outliers)
    into the real MBES surface across all 4 morphological zones, runs each filter
    (F01-F11), and computes Precision, Recall, F1-Score, and FPR per zone.
    """
    os.makedirs(out_dir, exist_ok=True)
    rng = np.random.default_rng(seed)
    mbes_grid = mbes_info["mbes_grid"].copy()
    zones = mbes_info["zones"]
    zone_names = mbes_info["zone_names"]
    dx, dy = mbes_info["dx"], mbes_info["dy"]

    corrupted = mbes_grid.copy()
    planted_mask = np.zeros_like(mbes_grid, dtype=bool)
    valid = mbes_info["valid_mask"]

    # Plant synthetic spikes (+1.8..+4.5m) & pits (-1.8..-4.5m) in each of the 4 zones
    for zid in [1, 2, 3, 4]:
        zr, zc = np.where(zones == zid)
        if len(zr) < 20:
            continue
        n_plant = max(5, int(len(zr) * outlier_frac_per_zone))
        chosen = rng.choice(len(zr), size=min(n_plant, len(zr)), replace=False)
        for idx in chosen:
            r0, c0 = int(zr[idx]), int(zc[idx])
            mag = float(rng.uniform(1.8, 4.5))
            sign = 1.0 if rng.random() < 0.5 else -1.0
            corrupted[r0, c0] += sign * mag
            planted_mask[r0, c0] = True

    rows = []
    for m_id in methods:
        p = DetectorParams(**{**base_params.__dict__, "method_id": m_id})
        det = detect_outliers_tiled(corrupted, valid, dx, dy, p)
        pred_flag = det["flagged"] & valid & (~det["insufficient"]) & (~det["fit_failed"])

        for zid, zname in zone_names.items():
            zm = (zones == zid) & valid
            if not np.any(zm):
                continue
            y_true = planted_mask[zm]
            y_pred = pred_flag[zm]
            tp = int(np.sum(y_true & y_pred))
            fp = int(np.sum((~y_true) & y_pred))
            fn = int(np.sum(y_true & (~y_pred)))
            tn = int(np.sum((~y_true) & (~y_pred)))
            prec = tp / max(tp + fp, 1)
            rec = tp / max(tp + fn, 1)
            f1 = (2.0 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
            fpr = fp / max(fp + tn, 1)
            rows.append({
                "Zone_ID": zid,
                "Zone_Name": zname,
                "Method_ID": m_id,
                "Method_Name": METHOD_REGISTRY.get(m_id, m_id),
                "TP": tp, "FP": fp, "FN": fn, "TN": tn,
                "Precision": round(prec, 4),
                "Recall": round(rec, 4),
                "F1_Score": round(f1, 4),
                "FPR": round(fpr, 4),
            })

    df_bench = pd.DataFrame(rows)
    bench_csv = os.path.join(out_dir, "MBES_4Zone_Synthetic_Benchmark.csv")
    df_bench.to_csv(bench_csv, index=False)

    # Best filter per zone
    best_rows = []
    for zid, zname in zone_names.items():
        sub = df_bench[df_bench["Zone_ID"] == zid]
        if len(sub) > 0:
            top = sub.sort_values(by=["F1_Score", "Precision"], ascending=[False, False]).iloc[0]
            best_rows.append(top.to_dict())
    df_best = pd.DataFrame(best_rows)
    df_best.to_csv(os.path.join(out_dir, "MBES_4Zone_Best_Filter_Per_Zone.csv"), index=False)

    # Plot F1-Score grouped bar chart across the 4 zones
    if len(df_bench) > 0:
        piv = df_bench.pivot(index="Method_ID", columns="Zone_Name", values="F1_Score")
        ax = piv.plot(kind="bar", figsize=(12, 5.5), edgecolor="black", width=0.75)
        ax.set_ylabel("F1-Score (Planted Outliers vs Natural Morphology)", fontweight="bold")
        ax.set_title("Filter Performance Across 4 MBES Morphological Zones (Slope × Texture)", fontweight="bold")
        ax.set_ylim(0, 1.08)
        ax.grid(axis="y", linestyle=":", alpha=0.5)
        plt.xticks(rotation=25)
        plt.tight_layout()
        plt.savefig(os.path.join(out_dir, "Fig_MBES_4Zone_Filter_Benchmark.png"), dpi=300, bbox_inches="tight")
        plt.close()

    return {
        "df_benchmark": df_bench,
        "df_best_per_zone": df_best,
        "benchmark_csv": bench_csv,
    }
