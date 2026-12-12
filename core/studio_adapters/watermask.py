# -*- coding: utf-8 -*-
"""Studio water masking adapter delegating directly to Bathymetrix-AI core.processing.preprocess."""

import hashlib
import json
from contextlib import ExitStack
from pathlib import Path
import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.vrt import WarpedVRT

from .osw import polygon_from_mask
from .progress import report
from .providers import file_hash, json_atomic
from .sensors import sensor_schema

if __package__ and "." in __package__:
    from ..processing.preprocess import (
        run_manual_mask,
        run_otsu_robust,
        run_smart_hybrid_masking,
        run_watermasking_plugin,
    )
else:
    from core.processing.preprocess import (
        run_manual_mask,
        run_otsu_robust,
        run_smart_hybrid_masking,
        run_watermasking_plugin,
    )

METHODS = [
    ("otsu", "Otsu · Automatic NDWI"),
    ("manual", "Manual NDWI threshold"),
    ("indices", "3 Indices · MNDWI / NWI / NDVI"),
    ("hybrid", "Smart Hybrid · Dynamic Auto"),
]


def _default_mask_kernel_size() -> int:
    try:
        try:
            from Bathymetrix_AI.qgis_interface.algorithms.SDB_01_Preprocessing import SDBPhase1Preprocessing
        except (ImportError, ValueError):
            from qgis_interface.algorithms.SDB_01_Preprocessing import SDBPhase1Preprocessing
        alg = SDBPhase1Preprocessing()
        alg.initAlgorithm()
        p = alg.parameterDefinition("MASK_KERNEL_SIZE")
        if p is not None:
            return int(p.defaultValue())
    except Exception:
        pass
    return 3


def signature(records, area) -> str:
    rows = [
        (r["path"], r["sha256"], r.get("use", True), r.get("spectral", {}).get("identity"))
        for r in records
    ]
    return hashlib.sha256(
        json.dumps(dict(roi=area.wgs84, records=rows), sort_keys=True).encode("utf-8")
    ).hexdigest()


def quality_for(record) -> dict:
    return record.get("spectral", {}).get("quality", {})


def available_methods(records):
    selected = [r for r in records if r.get("use", True)]
    methods = list(METHODS)
    for key, method, label in [
        ("SCL", "scl", "SCL · Water"),
        ("QA_PIXEL", "qa_pixel", "QA_PIXEL · Water"),
    ]:
        if selected and all(key in quality_for(r) for r in selected):
            methods.append((method, label))
    return methods


class _Feedback:
    def __init__(self, log):
        self.log = log

    def pushInfo(self, text):
        self.log(str(text))

    def pushWarning(self, text):
        self.log(str(text))

    def setProgress(self, val):
        pass

    def isCanceled(self):
        return False


def generate(records, area, root, method, threshold=0.0, log=lambda m: None, cancelled=lambda: False):
    if method not in dict(available_methods(records)):
        raise ValueError("Water method unavailable for these composites")
    sig = signature(records, area)
    identity = hashlib.sha256((sig + method + repr(float(threshold))).encode("utf-8")).hexdigest()
    folder = Path(root) / identity[:24]
    folder.mkdir(parents=True, exist_ok=True)
    manifest = folder / "water.json"
    state = (
        json.loads(manifest.read_text(encoding="utf-8"))
        if manifest.exists()
        else dict(schema=1, signature=sig, method=method, threshold=float(threshold), candidates=[], accepted=False)
    )
    k_size = _default_mask_kernel_size()
    selected = [r for r in records if r.get("use", True)]
    for number, record in enumerate(selected):
        if cancelled():
            raise InterruptedError("Water masking paused/cancelled")
        for spec in [*record["spectral"]["bands"].values(), *quality_for(record).values()]:
            if file_hash(spec["path"]) != spec["sha256"]:
                raise ValueError("Water Mask input changed; add/rebuild the composite again")
        cid = str(record["month"])
        old = next((v for v in state["candidates"] if v["id"] == cid), None)
        if (
            old
            and Path(old["polygon_path"]).is_file()
            and file_hash(old["polygon_path"]) == old["polygon_sha256"]
            and Path(old["mask_path"]).is_file()
            and file_hash(old["mask_path"]) == old["mask_sha256"]
        ):
            report(log, number + 1, len(selected), "Verified water candidate")
            continue

        schema = sensor_schema(record.get("sensor", record.get("settings", {}).get("sensor", "Sentinel-2")))
        bands = record["spectral"]["bands"]
        swir = "B11" if schema.name == "Sentinel-2" else "SR_B6"
        stack_path = folder / (cid + "-input.tif")
        mask_path = folder / (cid + "-mask.tif")

        with rasterio.open(record["path"]) as rgb:
            profile = rgb.profile.copy()
            profile.update(count=5, dtype="float32", nodata=np.nan)
            grid = dict(width=rgb.width, height=rgb.height, transform=list(rgb.transform)[:6], crs_wkt=rgb.crs.to_wkt())
            if method in ("scl", "qa_pixel"):
                key = "SCL" if method == "scl" else "QA_PIXEL"
                spec = quality_for(record)[key]
                if file_hash(spec["path"]) != spec["sha256"]:
                    raise ValueError("Quality source changed")
                with (
                    rasterio.open(spec["path"]) as src,
                    WarpedVRT(
                        src,
                        crs=rgb.crs,
                        transform=rgb.transform,
                        width=rgb.width,
                        height=rgb.height,
                        resampling=Resampling.nearest,
                        dtype="float32",
                        nodata=np.nan,
                    ) as view,
                ):
                    q = view.read(spec.get("index", 1), masked=True).filled(np.nan)
                valid = np.isfinite(q) & (q != 65535)
                if method == "scl":
                    water = valid & (q == 6)
                else:
                    codes = np.where(valid, q, 0).astype("uint16")
                    water = valid & ((codes & 128) != 0) & ((codes & 1) == 0)
                profile.update(count=1, dtype="uint8", nodata=255)
                with rasterio.open(mask_path, "w", **profile) as dst:
                    dst.write(np.where(valid, water, 255).astype("uint8"), 1)
            else:
                with ExitStack() as stack:
                    views = []
                    for role in ("blue", "green", "red", "nir", "swir"):
                        key = swir if role == "swir" else schema.roles[role]
                        spec = bands[key]
                        if file_hash(spec["path"]) != spec["sha256"]:
                            raise ValueError("Monthly band changed")
                        src = stack.enter_context(rasterio.open(spec["path"]))
                        views.append(
                            (
                                stack.enter_context(
                                    WarpedVRT(
                                        src,
                                        crs=rgb.crs,
                                        transform=rgb.transform,
                                        width=rgb.width,
                                        height=rgb.height,
                                        resampling=Resampling.nearest,
                                        dtype="float32",
                                        nodata=np.nan,
                                    )
                                ),
                                spec.get("index", 1),
                            )
                        )
                    dst = stack.enter_context(rasterio.open(stack_path, "w", **profile))
                    for _, window in rgb.block_windows(1):
                        if cancelled():
                            raise InterruptedError("Water input preparation paused/cancelled")
                        dst.write(
                            np.stack([view.read(index, window=window, masked=True).filled(np.nan) for view, index in views]),
                            window=window,
                        )
                fb = _Feedback(log)
                log("Water masking · month " + cid + " · " + dict(METHODS)[method])
                if method == "otsu":
                    run_otsu_robust(str(stack_path), str(mask_path), 2, 4, 0.0, k_size, fb)
                elif method == "manual":
                    run_manual_mask(str(stack_path), str(mask_path), 2, 4, float(threshold), k_size, fb)
                elif method == "indices":
                    run_watermasking_plugin(str(stack_path), str(mask_path), 1, 2, 3, 4, 5, k_size, fb)
                else:
                    run_smart_hybrid_masking(str(stack_path), str(mask_path), 1, 2, 3, 4, 5, k_size, fb)

        if cancelled():
            raise InterruptedError("Water masking paused/cancelled")
        with rasterio.open(mask_path) as src:
            mask = src.read(1) == 1
        geometry = polygon_from_mask(mask, grid)
        vector = folder / (cid + "-water.geojson")
        json_atomic(
            vector,
            dict(
                type="FeatureCollection",
                crs=dict(type="name", properties=dict(name=grid["crs_wkt"])),
                features=[dict(type="Feature", properties={}, geometry=geometry)],
            ),
        )
        row = dict(
            id=cid,
            record=record,
            polygon_path=str(vector),
            polygon_sha256=file_hash(vector),
            mask_path=str(mask_path),
            mask_sha256=file_hash(mask_path),
        )
        state["candidates"] = [v for v in state["candidates"] if v["id"] != cid] + [row]
        json_atomic(manifest, state)
        report(log, number + 1, len(selected), "Monthly water masks ready")
    return dict(state={**state, "run": str(folder)}, rows=state["candidates"])


def accept(state, candidate_id, records, area):
    if state["signature"] != signature(records, area):
        raise ValueError("Water inputs changed; generate again")
    folder = Path(state["run"])
    data = json.loads((folder / "water.json").read_text(encoding="utf-8"))
    row = next(v for v in data["candidates"] if v["id"] == candidate_id)
    if file_hash(row["polygon_path"]) != row["polygon_sha256"] or file_hash(row["mask_path"]) != row["mask_sha256"]:
        raise ValueError("Water candidate changed")
    data.update(accepted=True, selected_id=candidate_id, polygon_path=row["polygon_path"], polygon_sha256=row["polygon_sha256"])
    json_atomic(folder / "water.json", data)
    return {**data, "run": str(folder)}
