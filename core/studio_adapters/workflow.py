# -*- coding: utf-8 -*-
"""Batch OSW review, existing-polygon import, and shared acceptance for Studio."""

import hashlib
import json
import os
import uuid
from pathlib import Path
import numpy as np
import rasterio
from affine import Affine
from pyproj import CRS, Transformer
from rasterio.features import rasterize
from shapely.geometry import shape, mapping
from shapely.ops import transform, unary_union

from . import __version__
from .checkpoint import Paused
from .osw import (
    Cancelled,
    Method,
    OswError,
    check_cancel,
    file_hash,
    polygon_from_mask,
    read_band,
    scene_mask,
    settings_fingerprint,
)

SCHEMA = "bathymetrix-osw-review-v1"
# Data-only compatibility: manifests remain inside the explicitly opened project.
READ_SCHEMAS = (SCHEMA, "depthorbit-osw-review-v1")


def _json(path, payload):
    temp = path.with_name(path.name + ".tmp")
    with temp.open("w", encoding="utf-8") as stream:
        json.dump(payload, stream, ensure_ascii=False, allow_nan=False, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    temp.replace(path)


def _polygon(path, geometry, crs_wkt):
    _json(
        path,
        {
            "type": "FeatureCollection",
            "crs": {"type": "name", "properties": {"name": CRS.from_wkt(crs_wkt).to_string()}},
            "features": [{"type": "Feature", "properties": {}, "geometry": geometry}],
        },
    )


def _raster(path, mask, grid):
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        width=grid["width"],
        height=grid["height"],
        count=1,
        dtype="uint8",
        crs=grid["crs_wkt"],
        transform=Affine(*grid["transform"]),
        nodata=0,
        compress="deflate",
    ) as dst:
        dst.write(mask.astype(np.uint8), 1)


def _new_run(output_root, scene_ids):
    if not scene_ids or any(not isinstance(x, str) or not x for x in scene_ids) or len(set(scene_ids)) != len(scene_ids):
        raise OswError("Select distinct nonempty image IDs")
    root = Path(output_root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    run = root / ("osw-" + uuid.uuid4().hex)
    run.mkdir()
    (run / "candidates").mkdir()
    return run


def _contained(run, value):
    path = run / value
    resolved = path.resolve()
    if path.is_symlink() or not resolved.is_relative_to(run.resolve()):
        raise OswError("OSW artifact path escapes its run")
    return resolved


def _clean_candidates(run, candidates):
    for c in candidates:
        folder = _contained(run, c["folder"])
        if folder.parent != (run / "candidates").resolve():
            raise OswError("Invalid candidate folder")
        if folder.exists():
            allowed = {"polygon.geojson", "mask.tif"}
            if any(child.name not in allowed for child in folder.iterdir()):
                raise OswError("Unrecognized file in candidate folder; cleanup stopped")
            for name in allowed:
                path = _contained(run, c["folder"] + "/" + name)
                if path.exists():
                    path.unlink()
            folder.rmdir()


def build_candidates(scenes, method, output_root, *, cancelled=lambda: False):
    method = Method(method)
    scenes = list(scenes)

    def stamp(value):
        if isinstance(value, dict):
            result = {k: stamp(v) for k, v in value.items() if k != "preview_path"}
            if "path" in result:
                result["path"] = file_hash(result["path"])
            return result
        if isinstance(value, list):
            return [stamp(v) for v in value]
        return value

    fp = settings_fingerprint()
    request_key = hashlib.sha256(json.dumps([stamp(scenes), method.value, fp], sort_keys=True).encode()).hexdigest()
    run = None
    manifest = None
    if Path(output_root).is_dir():
        for saved in Path(output_root).glob("osw-*/run.json"):
            data = json.loads(saved.read_text(encoding="utf-8"))
            if data.get("request_key") == request_key and data.get("state") == "paused":
                run = saved.parent
                manifest = data
                break
    if run is None:
        run = _new_run(output_root, [s["id"] for s in scenes])
    manifest = manifest or {
        "schema": SCHEMA,
        "engine_version": __version__,
        "state": "building",
        "method": method.value,
        "settings_id": fp,
        "scenes": [],
        "candidates": [],
        "request_key": request_key,
    }
    _json(run / "run.json", manifest)
    try:
        for index, scene in enumerate(scenes):
            check_cancel(cancelled)
            existing = next((c for c in manifest["candidates"] if c["id"] == scene["id"]), None)
            if existing and existing.get("mask_sha256"):
                if file_hash(run / existing["folder"] / "mask.tif") != existing["mask_sha256"] or file_hash(run / existing["folder"] / "polygon.geojson") != existing["polygon_sha256"]:
                    raise OswError("Paused OSW candidate changed")
                continue
            mask, grid, info, receipts = scene_mask(scene, method, cancelled)
            folder = "candidates/" + str(index)
            (run / folder).mkdir(exist_ok=True)
            c = {"id": scene["id"], "folder": folder}
            manifest["candidates"].append(c)
            _raster(run / folder / "mask.tif", mask, grid)
            _polygon(run / folder / "polygon.geojson", polygon_from_mask(mask, grid), grid["crs_wkt"])
            c.update(
                polygon_sha256=file_hash(run / folder / "polygon.geojson"),
                mask_sha256=file_hash(run / folder / "mask.tif"),
            )
            manifest["scenes"].append(
                {
                    "id": scene["id"],
                    "grid": grid,
                    "sources": receipts,
                    "preview_path": scene.get("preview_path"),
                    "summary": info,
                }
            )
            _json(run / "run.json", manifest)
        check_cancel(cancelled)
        manifest["state"] = "ready"
        _json(run / "run.json", manifest)
    except Exception as exc:
        if isinstance(exc, Paused):
            manifest["state"] = "paused"
            _json(run / "run.json", manifest)
            raise
        manifest["state"] = "cancelled" if isinstance(exc, (Cancelled, InterruptedError)) else "failed"
        _json(run / "run.json", manifest)
        _clean_candidates(run, manifest["candidates"])
        raise
    return run


def import_polygon(vector_path, scenes, output_root, *, layer=None):
    import fiona
    path = Path(vector_path).resolve()
    if path.suffix.lower() in (".json", ".geojson"):
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
        if not raw.get("crs"):
            raise OswError("Supply a polygon file with an explicit declared CRS")
    if layer is None and path.suffix.lower() == ".gpkg":
        layers = fiona.listlayers(path)
        for candidate in layers:
            with fiona.open(path, layer=candidate) as probe:
                geom_name = (probe.schema or {}).get("geometry", "")
                if "Polygon" in str(geom_name) or len(probe) > 0:
                    layer = candidate
                    break
    kwargs = {"layer": layer} if layer is not None else {}
    with fiona.open(path, **kwargs) as source:
        if not source.crs_wkt:
            raise OswError("Imported polygon has no declared CRS")
        crs = CRS.from_wkt(source.crs_wkt).to_wkt()
        geometries = []
        for feature in source:
            raw_geom = feature.get("geometry")
            if not raw_geom:
                continue
            geom = shape(raw_geom)
            if getattr(geom, "has_z", False):
                geom = transform(lambda x, y, z=None: (x, y), geom)
            if not geom.is_valid:
                geom = geom.buffer(0)
            geometries.append(geom)
    if not geometries or any(g.is_empty or not g.is_valid or g.geom_type not in ("Polygon", "MultiPolygon") for g in geometries):
        raise OswError("Import requires valid nonempty polygons")
    geometry = unary_union(geometries)
    scenes = list(scenes)
    scene_records = []
    for scene in scenes:
        if scene.get("quantity") != "surface_reflectance":
            raise OswError("Declare source reflectance inputs")
        _, grid, receipt = read_band(scene["bands"]["blue"])
        scene_records.append({"id": scene["id"], "grid": grid, "sources": {"blue": receipt}, "preview_path": scene.get("preview_path")})
    run = _new_run(output_root, [s["id"] for s in scenes])
    (run / "candidates/0").mkdir()
    _polygon(run / "candidates/0/polygon.geojson", mapping(geometry), crs)
    source_files = [path]
    if path.suffix.lower() == ".shp":
        source_files = sorted(f for f in path.parent.glob(path.stem + ".*") if f.is_file())
    imported_receipts = [{"path": str(f), "sha256": file_hash(f)} for f in source_files]
    c = {"id": "imported", "folder": "candidates/0", "polygon_sha256": file_hash(run / "candidates/0/polygon.geojson")}
    _json(
        run / "run.json",
        {
            "schema": SCHEMA,
            "engine_version": __version__,
            "state": "ready",
            "method": "existing_polygon",
            "settings_id": settings_fingerprint(),
            "scenes": scene_records,
            "imported_sources": imported_receipts,
            "candidates": [c],
        },
    )
    return run


def review(run_path):
    run = Path(run_path).resolve()
    manifest = json.loads((run / "run.json").read_text(encoding="utf-8"))
    if manifest.get("schema") not in READ_SCHEMAS or manifest.get("state") not in ("ready", "accepted"):
        raise OswError("No complete OSW review is available")
    if manifest["state"] == "accepted":
        canonical = _contained(run, "accepted/polygon.geojson")
        if file_hash(canonical) != manifest["accepted_polygon_sha256"]:
            raise OswError("The accepted polygon has changed")
        return {"state": "accepted", "polygon_path": str(canonical), "selected_id": manifest["selected_id"], "scenes": manifest["accepted_views"]}
    by_id = {s["id"]: s for s in manifest["scenes"]}
    return {
        "state": "ready",
        "method": manifest["method"],
        "candidates": [
            {
                "id": c["id"],
                "polygon_path": str(_contained(run, c["folder"] + "/polygon.geojson")),
                "preview_path": by_id.get(c["id"], {}).get("preview_path"),
                "summary": by_id.get(c["id"], {}).get("summary", {}),
            }
            for c in manifest["candidates"]
        ],
    }


def accept(run_path, candidate_id, *, cancelled=lambda: False):
    run = Path(run_path).resolve()
    manifest = json.loads((run / "run.json").read_text(encoding="utf-8"))
    if manifest.get("schema") not in READ_SCHEMAS:
        raise OswError("Unknown OSW run schema")
    if manifest["state"] == "accepted":
        if candidate_id != manifest["selected_id"]:
            raise OswError("This run already has a different accepted polygon")
        canonical = _contained(run, "accepted/polygon.geojson")
        if file_hash(canonical) != manifest["accepted_polygon_sha256"]:
            raise OswError("The accepted polygon has changed")
        _clean_candidates(run, manifest["candidates"])
        return review(run)
    if manifest["state"] != "ready" or manifest["settings_id"] != settings_fingerprint():
        raise OswError("OSW review is stale or incomplete")
    candidate = next((c for c in manifest["candidates"] if c["id"] == candidate_id), None)
    if candidate is None:
        raise OswError("Unknown OSW candidate")
    polygon_path = _contained(run, candidate["folder"] + "/polygon.geojson")
    if file_hash(polygon_path) != candidate["polygon_sha256"]:
        raise OswError("The reviewed candidate has changed")
    if "mask_sha256" in candidate:
        mask_path = _contained(run, candidate["folder"] + "/mask.tif")
        if file_hash(mask_path) != candidate["mask_sha256"]:
            raise OswError("The reviewed candidate mask has changed")
    for scene in manifest["scenes"]:
        for receipt in scene["sources"].values():
            if file_hash(receipt["path"]) != receipt["sha256"]:
                raise OswError("Source imagery changed; rebuild the OSW review")
    for source in manifest.get("imported_sources", []):
        if file_hash(source["path"]) != source["sha256"]:
            raise OswError("Imported source changed; import it again")
    data = json.loads(polygon_path.read_text(encoding="utf-8"))
    geometry = shape(data["features"][0]["geometry"])
    source_crs = CRS.from_user_input(data["crs"]["properties"]["name"])
    accepted = _contained(run, "accepted")
    accepted.mkdir(exist_ok=True)
    views = []
    for index, scene in enumerate(manifest["scenes"]):
        check_cancel(cancelled)
        grid = scene["grid"]
        target = CRS.from_wkt(grid["crs_wkt"])
        projected = geometry if target == source_crs else transform(Transformer.from_crs(source_crs, target, always_xy=True).transform, geometry)
        if not projected.is_valid or projected.is_empty:
            raise OswError("Cannot reproject shared OSW polygon")
        values = rasterize(
            [(mapping(projected), 1)],
            out_shape=(grid["height"], grid["width"]),
            transform=Affine(*grid["transform"]),
            fill=0,
            dtype="uint8",
        )
        valid = np.ones(values.shape, dtype=bool)
        for role, receipt in scene["sources"].items():
            source_values, _, _ = read_band(receipt, grid)
            valid &= np.isfinite(source_values)
            if role == "domain":
                valid &= source_values == 1
            elif role in ("blue", "green"):
                valid &= source_values > 0
        values[~valid] = 0
        mask_path = "accepted/image-" + str(index) + "-mask.tif"
        _raster(_contained(run, mask_path), values, grid)
        views.append({"id": scene["id"], "mask_path": str(run / mask_path), "preview_path": scene.get("preview_path"), "grid": grid})
    check_cancel(cancelled)
    _json(accepted / "polygon.geojson", data)
    manifest.update(
        state="accepted",
        selected_id=candidate_id,
        accepted_views=views,
        accepted_polygon_sha256=file_hash(accepted / "polygon.geojson"),
    )
    _json(run / "run.json", manifest)
    _clean_candidates(run, manifest["candidates"])
    return review(run)
