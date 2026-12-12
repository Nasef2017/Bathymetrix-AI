# -*- coding: utf-8 -*-
"""Read-only project intake and domain consistency verification for Studio."""

from contextlib import ExitStack
from datetime import datetime, timezone
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import re
import struct
import uuid
import numpy as np

from .domain import intersection
from .in_situ import inspect as inspect_insitu, is_insitu
from .point_filter_policy import policy as point_filter_policy
from .point_quality import POLICY as POINT_QC_POLICY, huber_variance_fit
from .sensors import sensor_schema


def _sha256(path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _json_write(path, payload) -> None:
    tmp = Path(str(path) + f".{uuid.uuid4().hex}.tmp")
    tmp.write_text(json.dumps(payload, indent=2, allow_nan=False), encoding="utf-8")
    os.replace(tmp, path)


def _read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _local(root, value) -> Path:
    path = Path(value).resolve()
    if not path.is_relative_to(Path(root).resolve()) or not path.is_file():
        raise ValueError("Required project file is missing/outside saved project: " + str(path))
    return path


def _same_source_number(csv_value, snapshot_value) -> bool:
    if isinstance(snapshot_value, bool):
        return False
    try:
        left, right = float(csv_value), float(snapshot_value)
        if not math.isfinite(left) or not math.isfinite(right):
            return False
        try:
            saved_bits = struct.pack("!f", right)
        except (OverflowError, struct.error):
            return math.isclose(left, right, rel_tol=0, abs_tol=1e-10)
        if struct.unpack("!f", saved_bits)[0] == right:
            return struct.pack("!f", left) == saved_bits
        return math.isclose(left, right, rel_tol=0, abs_tol=1e-10)
    except (TypeError, ValueError, OverflowError, struct.error):
        return False


def _confidence_meets_review(csv_value, snapshot_value, threshold) -> bool:
    if not _same_source_number(csv_value, snapshot_value):
        return False
    source = float(snapshot_value)
    if not 0 <= source <= 1:
        return False
    if threshold is None:
        return True
    if isinstance(threshold, bool):
        return False
    try:
        limit = float(threshold)
    except (TypeError, ValueError, OverflowError):
        return False
    return math.isfinite(limit) and 0 <= limit <= 1 and source >= limit


def _day(value, source_reference=None):
    if re.fullmatch(r"[+-]?\d+", str(value).strip()):
        return datetime.fromtimestamp(int(value) // 1_000_000_000, tz=timezone.utc).date()
    stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        if source_reference != "UTC":
            raise ValueError("Ambiguous point timestamp timezone")
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp.astimezone(timezone.utc).date()


def inspect_project(project_json, *, use_osw: bool, use_water: bool = False):
    if type(use_osw) is not bool:
        raise ValueError("Choose optional OSW explicitly")
    path = Path(project_json).resolve()
    root = path.parent
    data = _read(path)
    if data.get("schema") != 1 or not data.get("reviewed") or not data.get("points_approved"):
        raise ValueError("Save a project with accepted monthly review and accepted reference-point selection")
    schema = sensor_schema(data.get("sensor"))
    epsg = int(data["epsg"])
    crs = None

    def _use_qgis_main():
        try:
            from qgis.core import QgsApplication
            from ...qgis_interface.studio.qt_compat import QThread
            app = QgsApplication.instance()
            return app is not None and QThread.currentThread() == app.thread()
        except Exception:
            return False

    if _use_qgis_main():
        from qgis.core import QgsCoordinateReferenceSystem
        target = QgsCoordinateReferenceSystem.fromEpsgId(epsg)
        if not target.isValid() or not (32601 <= epsg <= 32660 or 32701 <= epsg <= 32760):
            raise ValueError("Saved study CRS must be UTM")
        crs = f"EPSG:{epsg}"

        def _same_utm_crs(accepted_crs):
            text = str(accepted_crs).strip()
            other = QgsCoordinateReferenceSystem.fromEpsgId(int(text[5:])) if text.upper().startswith("EPSG:") and text[5:].isdigit() else QgsCoordinateReferenceSystem()
            if not other.isValid() and not other.createFromWkt(text):
                other = QgsCoordinateReferenceSystem(text)
            if other.isValid():
                return target == other
            from pyproj import CRS
            return CRS.from_user_input(accepted_crs) == CRS.from_epsg(epsg)
    else:
        from pyproj import CRS
        crs = CRS.from_epsg(epsg)
        if not crs.utm_zone:
            raise ValueError("Saved study CRS must be UTM")

        def _same_utm_crs(accepted_crs):
            return CRS.from_user_input(accepted_crs) == crs

    atl = data.get("atl") or {}
    source = _local(root, atl["path"])
    from .runtime_paths import accepted_selection_path
    accepted_path = _local(root, accepted_selection_path(root, atl.get("source_kind")))
    accepted = _read(accepted_path)
    if Path(accepted["source"]).resolve() != source or accepted.get("query_signature") != atl.get("query_signature"):
        raise ValueError("Accepted points refer to a different reference dataset")

    if is_insitu(data):
        source, provenance_path, _ = inspect_insitu(data, root)
        height = "ortho_h"
        query = atl["query_signature"]
        sig = hashlib.sha256(json.dumps({"query": query, "point_date_filter": None}, sort_keys=True).encode()).hexdigest()
        if accepted.get("selection_signature") != sig or accepted.get("threshold") is not None or accepted.get("point_date_filter") is not None:
            raise ValueError("In-situ acceptance changed")
        if not _same_utm_crs(accepted["project_crs"]):
            raise ValueError("Accepted coordinate CRS changed")
    else:
        current_query = {"roi": data["area"], "start": data["icesat_start"], "end": data["icesat_end"], "confidence": round(data["threshold"], 2)}
        query = hashlib.sha256(json.dumps(current_query, sort_keys=True).encode()).hexdigest()
        sig = hashlib.sha256(json.dumps({"query": query, "point_date_filter": data.get("point_date_filter")}, sort_keys=True).encode()).hexdigest()
        if sig != accepted.get("selection_signature") or data.get("point_date_filter") != accepted.get("point_date_filter"):
            raise ValueError("Review date/confidence settings changed after Accept")
        if (data["threshold"] if data.get("filter_on") else None) != accepted.get("threshold"):
            raise ValueError("Confidence review state differs from accepted selection")
        if not _same_utm_crs(accepted["project_crs"]):
            raise ValueError("Accepted coordinate CRS changed")
        provenance_path = _local(root, source.with_name("atl24_provenance.json"))
        provenance = _read(provenance_path)
        height = atl.get("height_field")
        if height not in ("ortho_h", "h_ortho") or provenance.get("endpoint") != "atl24x":
            raise ValueError("Verified ATL24 orthometric height source is required; no ellipsoid substitution")

    records = [record for record in data.get("composites", []) if record.get("use", True)]
    if not records or len({record["month"] for record in records}) != len(records):
        raise ValueError("Accept distinct nonempty monthly Medians")
    for record in records:
        receipt = record.get("spectral")
        if not receipt or set(receipt["bands"]) != set(schema.bands):
            raise ValueError("Complete the selected sensor spectral Medians first; RGB-only is insufficient")
        for spec in receipt["bands"].values():
            band = _local(root, spec["path"])
            if _sha256(band) != spec["sha256"]:
                raise ValueError("A reviewed monthly spectral band changed")

    polygon = None
    if use_osw:
        state = data.get("osw") or {}
        if not state.get("accepted"):
            raise ValueError("Requested OSW has not been accepted")
        expected = hashlib.sha256(
            json.dumps(
                {
                    **({"deep_reference": state["deep_reference"]} if state.get("deep_reference") is not None else {}),
                    "roi": data["area"],
                    "records": [(record.get("path"), record.get("sha256"), record.get("use", True), record.get("settings")) for record in data.get("composites", [])],
                },
                sort_keys=True,
            ).encode()
        ).hexdigest()
        if expected != state.get("signature"):
            raise ValueError("OSW monthly-input signature changed; review again")
        run = _local(root, Path(state["run"]) / "run.json")
        manifest = _read(run)
        polygon = _local(root, run.parent / "accepted/polygon.geojson")
        if manifest.get("state") != "accepted" or _sha256(polygon) != manifest.get("accepted_polygon_sha256"):
            raise ValueError("Canonical accepted OSW is missing/changed")

    dom = intersection(data, root, use_water=use_water, use_osw=use_osw, osw_path=polygon)
    return dict(
        domain=dom,
        path=path,
        root=root,
        data=data,
        records=records,
        source=source,
        accepted=accepted,
        accepted_path=accepted_path,
        provenance_path=provenance_path,
        height_field=height,
        crs=crs,
        osw_polygon=polygon,
        schema=schema,
    )
