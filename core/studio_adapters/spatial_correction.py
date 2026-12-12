# -*- coding: utf-8 -*-
"""
Studio Stage 4 additive correction (Mean Shift + GPR Spatial Residual Correction)
aligned with Bathymetrix-AI Phase 04 (SDB_04_Spatial_Retraining / evaluators.py).
"""
from .runtime_paths import project_path

import csv
import hashlib
import json
import os
import uuid
from contextlib import ExitStack
from pathlib import Path
import numpy as np

from .checkpoint import Checkpoints, digest
from .control_points import file_identity, review

V8_GPR = {
    "length_scale": 100.0,
    "length_scale_bounds": [10.0, 10000.0],
    "constant": 1.0,
    "constant_bounds": [0.001, 1000.0],
    "alpha": 0.1,
    "n_restarts_optimizer": 2,
    "random_state": 42,
    "normalize_y": False,
    "minimum_valid_pairs": 5,
    "point_subsampling": False,
}


def sha(p) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def write_json(path, data) -> None:
    temp = Path(str(path) + f".{uuid.uuid4().hex}.tmp")
    temp.write_text(json.dumps(data, indent=2, allow_nan=False), encoding="utf-8")
    os.replace(temp, path)


def baseline(project, source, stage3_run):
    root = Path(project).resolve()
    run = Path(stage3_run).resolve()
    source = Path(source).resolve()
    from .runtime_paths import is_stage3_path
    if not is_stage3_path(root, run):
        raise ValueError("Select a saved Stage3 run in this project")
    data = json.loads((root / "project.json").read_text(encoding="utf-8"))
    current = data.get("processing_result") or {}
    if Path(current.get("run", "")).resolve() != run:
        raise ValueError("Accepted Stage3 run changed")
    if "5" in data.get("reset_stale", {}):
        raise ValueError("Review Stage3 again after Reset")
    from .project_input import inspect_project
    inspected = inspect_project(
        root / "project.json",
        use_osw=current.get("used_osw", False),
        use_water=current.get("used_water", False),
    )
    status = json.loads((run / "status.json").read_text(encoding="utf-8"))
    if status.get("status") != "complete":
        raise ValueError("Stage3 result incomplete")
    allowed = [status["combined_raster"]] + [r["filtered_raster"] for r in status["outputs"]]
    if source not in [Path(p).resolve() for p in allowed] or not is_stage3_path(root, source):
        raise ValueError("Choose the final Global or final monthly Stage3 map")

    def clean(value):
        if isinstance(value, dict):
            return {k: clean(v) for k, v in value.items() if not k.startswith("_")}
        if isinstance(value, list):
            return [clean(v) for v in value]
        return value

    scientific = clean(
        {
            key: data.get(key)
            for key in (
                "area", "epsg", "year", "months", "count", "sensor", "point_date_filter",
                "threshold", "filter_on", "icesat_start", "icesat_end", "reviewed",
                "points_approved", "composites", "atl", "osw", "water", "use_water", "use_osw",
            )
        }
    )
    if not data.get("point_data_filter", True):
        scientific["point_data_filter"] = False
    if (data.get("atl") or {}).get("source_kind") == "insitu":
        for key in ("icesat_start", "icesat_end", "threshold", "filter_on", "point_date_filter"):
            scientific.pop(key, None)
    scientific["atl"] = {key: (data.get("atl") or {}).get(key) for key in ("path", "count", "query_signature")}
    scientific["accepted_points_sha256"] = sha(inspected["accepted_path"])
    scientific["point_source_sha256"] = sha(inspected["source"])
    scientific_sha = hashlib.sha256(json.dumps(scientific, sort_keys=True).encode()).hexdigest()
    return {
        "scientific_inputs_sha256": scientific_sha,
        "raster": str(source),
        "raster_sha256": sha(source),
        "stage3_run": str(run),
        "stage3_status_sha256": sha(run / "status.json"),
        "processing_result": current,
        "stage3_input_signature": current.get("input_signature"),
    }


def verify_snapshot(project, snapshot, spec):
    actual = baseline(project, snapshot["raster"], snapshot["stage3_run"])
    if actual != snapshot:
        raise ValueError("Stage3 baseline changed; review correction again")
    if file_identity(spec["path"]) != spec["identity"]:
        raise ValueError("Control-point source changed; review it again")


def run(project, snapshot, spec, *, mean_shift, spatial, review_identity, cancelled=lambda: False, progress=lambda e: None):
    import rasterio
    from sklearn.gaussian_process import GaussianProcessRegressor
    from sklearn.gaussian_process.kernels import ConstantKernel, RBF

    if not (mean_shift or spatial):
        raise ValueError("Enable Mean Shift, Spatial correction, or both")
    project = Path(project).resolve()
    verify_snapshot(project, snapshot, spec)
    progress({"phase": "control_review", "percent": 0})
    audit = review(snapshot["raster"], spec, cancelled, progress)
    identity = hashlib.sha256(json.dumps(audit, sort_keys=True, allow_nan=False).encode()).hexdigest()
    if identity != review_identity:
        raise ValueError("Control-point review changed; review before correction")
    if audit["valid"] < V8_GPR["minimum_valid_pairs"]:
        raise ValueError("V8 requires at least 5 valid control/raster pairs")

    valid = [r for r in audit["rows"] if r["status"] == "valid"]
    coords = np.asarray([[r["row"], r["column"]] for r in valid], dtype=np.float64)
    raw = np.asarray([r["residual_m"] for r in valid], dtype=np.float64)
    mean = float(np.mean(raw)) if mean_shift else 0.0
    residuals = raw - mean
    progress({"phase": "mean_shift", "percent": 100, "offset_m": mean, "points": len(valid)})

    key = digest((sha(Path(__file__)), snapshot, spec, mean_shift, spatial, identity, V8_GPR))
    cache = Checkpoints(project_path(project, 'cache/stage4-checkpoints') / key)
    model = None
    if spatial:
        def fit():
            if cancelled():
                raise InterruptedError("Correction cancelled before GPR fitting")
            progress({"phase": "gpr_fit", "percent": None, "points": len(coords)})
            kernel = ConstantKernel(V8_GPR["constant"], tuple(V8_GPR["constant_bounds"])) * RBF(
                length_scale=V8_GPR["length_scale"],
                length_scale_bounds=tuple(V8_GPR["length_scale_bounds"]),
            )
            m = GaussianProcessRegressor(
                kernel=kernel,
                alpha=V8_GPR["alpha"],
                n_restarts_optimizer=V8_GPR["n_restarts_optimizer"],
                random_state=V8_GPR["random_state"],
                normalize_y=V8_GPR["normalize_y"],
            )
            m.fit(coords, residuals)
            if cancelled():
                raise InterruptedError("Correction cancelled after GPR fitting")
            return m

        model = cache.memo("gpr", None, fit)
        progress({"phase": "gpr_ready", "percent": 100, "points": len(coords)})

    if cancelled():
        raise InterruptedError("Correction cancelled before output")
    from .runtime_paths import phase4_results_dir
    folder = phase4_results_dir(project)
    folder.mkdir(parents=True, exist_ok=True)
    status = {
        "schema": "bathymetrix.stage4.v1",
        "status": "running",
        "baseline": snapshot,
        "controls": spec,
        "review_identity": identity,
        "mean_shift": bool(mean_shift),
        "spatial": bool(spatial),
        "offset_m": mean,
        "valid_points": len(valid),
        "total_points": audit["total"],
        "gpr": V8_GPR if spatial else None,
        "sign_normalization": audit.get("sign_normalization"),
        "datum_conversion": audit.get("datum_conversion"),
        "conversion_summary": audit.get("conversion_summary"),
        "postfilters": "none;Stage6only",
        "external_validation_performed": False,
        "artifacts": [],
    }
    write_json(folder / "status.json", status)
    try:
        with (folder / "ControlPoint_Residuals.csv").open("w", encoding="utf-8", newline="") as stream:
            fields = sorted({k for r in audit["rows"] for k in r})
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            writer.writerows(audit["rows"])

        stamp = Path(snapshot["raster"]).stem
        mode = ("MeanShift" if mean_shift else "") + ("_" if mean_shift and spatial else "") + ("Spatial" if spatial else "")
        definitions = [
            ("corrected", f"{stamp}_Corrected_{mode}.tif", "Corrected SDB", "orthometric_height_m"),
            ("total", f"{stamp}_TotalCorrection_m.tif", "Total additive correction", "correction_m"),
        ]
        if mean_shift:
            definitions += [
                ("shifted", f"{stamp}_MeanShiftOnly.tif", "Mean Shift SDB", "orthometric_height_m"),
                ("offset", f"{stamp}_MeanShiftOffset_m.tif", "Constant Mean Shift", "correction_m"),
            ]
        if spatial:
            definitions += [("surface", f"{stamp}_SpatialResidual_m.tif", "Spatial residual correction", "correction_m")]

        with ExitStack() as stack:
            src = stack.enter_context(rasterio.open(snapshot["raster"]))
            profile = src.profile.copy()
            profile.update(dtype="float32", nodata=np.nan, count=1, compress="deflate")
            readers = {}
            windows = list(src.block_windows(1))
            for kind, name, label, quantity in definitions:
                path = folder / name
                dst = stack.enter_context(rasterio.open(path, "w", **profile))
                readers[kind] = dst
                tags = {
                    **src.tags(),
                    "stage": "4_correction",
                    "postprocessing": "none_stage7",
                    "control_sign_convention": spec["convention"],
                    "control_points": str(len(valid)),
                    "mean_shift_m": str(mean),
                    "display_kind": "correction_m" if quantity == "correction_m" else "seafloor_elevation",
                    "target_quantity": quantity,
                    "baseline_sha256": snapshot["raster_sha256"],
                    "correction_reference": "Same as baseline; user confirmed control reference; no vertical transformation",
                }
                if spec.get("datum_policy"):
                    conversion = audit["datum_conversion"]
                    tags.update(
                        correction_reference=conversion["route"],
                        vertical_reference=conversion["output_reference"],
                        datum_policy=spec["datum_policy"],
                        source_control_datum=spec["datum_code"],
                        datum_approximation=str(conversion["msl_egm2008_approximation"]).lower(),
                        egm2008_msl_relation="no geoid shift computed" if conversion["msl_egm2008_approximation"] else "not applicable; same EGM2008 reference",
                    )
                dst.update_tags(**tags)
                dst.set_band_description(1, label + " (m)")
                dst.set_band_unit(1, "m")
                status["artifacts"].append({"kind": kind, "label": label, "path": str(path), "quantity": quantity})

            for done, (_, window) in enumerate(windows, 1):
                if cancelled():
                    raise InterruptedError("Correction cancelled")
                values = src.read(1, window=window, masked=True).astype("float64").filled(np.nan)
                finite = np.isfinite(values)
                surface = np.zeros_like(values)
                if spatial and finite.any():
                    rr, cc = np.where(finite)
                    pairs = np.column_stack((rr + int(window.row_off), cc + int(window.col_off)))
                    for start in range(0, len(pairs), 5000):
                        if cancelled():
                            raise InterruptedError("Spatial prediction cancelled")
                        surface[rr[start : start + 5000], cc[start : start + 5000]] = model.predict(pairs[start : start + 5000])
                computed = {
                    "corrected": values + mean + surface,
                    "total": np.full_like(values, mean) + surface,
                    "shifted": values + mean,
                    "offset": np.full_like(values, mean),
                    "surface": surface,
                }
                for kind, dst in readers.items():
                    result = np.where(finite, computed[kind], np.nan).astype("float32")
                    if not np.isfinite(result[finite]).all():
                        raise ValueError("Nonfinite correction prediction; result not published")
                    dst.write(result, 1, window=window)
                progress({"phase": "correction_map", "percent": 100 * done / max(1, len(windows))})

        if cancelled():
            raise InterruptedError("Correction cancelled before publication")
        verify_snapshot(project, snapshot, spec)
        for artifact in status["artifacts"]:
            artifact["sha256"] = sha(artifact["path"])
            if artifact["kind"] == "corrected":
                import shutil
                shutil.copy2(artifact["path"], folder / "Phase04_Final_Depth_OSW_Clipped.tif")
        status["status"] = "complete"
        write_json(folder / "status.json", status)
        return folder
    except BaseException:
        status["status"] = "cancelled" if cancelled() else "failed"
        write_json(folder / "status.json", status)
        raise
