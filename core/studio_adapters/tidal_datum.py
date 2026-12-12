# -*- coding: utf-8 -*-
"""NASA GOT4.10c tidal datum helper reusing Bathymetrix-AI's Tidal_Datum_Converter constants."""

import hashlib
import json
import os
import tarfile
import urllib.request
from ...infrastructure.secure_http import open_https
import uuid
from pathlib import Path
import numpy as np

try:
    from Bathymetrix_AI.qgis_interface.algorithms.Tidal_Datum_Converter import (
        GOT410C_REMOTE_URL as URL,
        get_default_got410c_dir,
    )
except Exception:
    try:
        from qgis_interface.algorithms.Tidal_Datum_Converter import (
            GOT410C_REMOTE_URL as URL,
            get_default_got410c_dir,
        )
    except Exception:
        URL = "https://earth.gsfc.nasa.gov/sites/default/files/2023-12/got4.10c.tar.gz"

        def get_default_got410c_dir():
            local_app = os.environ.get("LOCALAPPDATA") or str(Path.home())
            return str(Path(local_app) / "Bathymetrix_AI" / "tide_models" / "GOT4.10c")


ARCHIVE_SHA = "2431decebe847414925289e4904bce09709bf668ce3c888700cc884a1236e038"  # pragma: allowlist secret
CONSTITUENTS = ("m2", "s2", "k1", "o1", "n2", "p1", "k2", "q1", "s1", "m4")
DATUMS = ("EGM2008", "MSL", "LAT", "HAT", "MHWS", "MHWN", "MLWN", "MLWS", "MLLW")
POLICY = "got410c-v8-amplitudes-to-msl-approx-v1"


def sha(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _json(path, value) -> None:
    temp = Path(str(path) + "." + uuid.uuid4().hex + ".tmp")
    temp.write_text(json.dumps(value, indent=2), encoding="utf-8")
    os.replace(temp, path)


def parse_grid(stream):
    header = [stream.readline().decode("ascii") for _ in range(7)]
    if "(cm)" not in header[0].lower():
        raise ValueError("GOT amplitude unit is not verified as cm")
    ny, nx = map(int, header[2].split())
    south, north = map(float, header[3].split())
    west, east = map(float, header[4].split())
    missing = float(header[5].split()[0])
    need = ny * nx
    if (ny, nx) != (361, 720):
        raise ValueError("Unexpected GOT4.10c grid dimensions")
    parts = []
    count = 0
    for line in stream:
        values = np.fromstring(line.decode("ascii"), sep=" ")
        if not len(values):
            raise ValueError("GOT amplitude grid ended early")
        parts.append(values)
        count += len(values)
        if count >= need:
            break
    if count != need:
        raise ValueError("Invalid GOT amplitude sample count")
    a = np.concatenate(parts).reshape(ny, nx)
    a[(a == missing) | ~np.isfinite(a) | (a < 0)] = np.nan
    return np.linspace(south, north, ny), np.linspace(west, east, nx), a / 100.0


def ensure_model(folder=None, cancelled=lambda: False, progress=lambda e: None):
    folder = Path(folder) if folder else Path(get_default_got410c_dir())
    folder.mkdir(parents=True, exist_ok=True)
    data = folder / "ocean-amplitudes-m.npz"
    manifest = folder / "model.json"
    if data.is_file() and manifest.is_file():
        meta = json.loads(manifest.read_text(encoding="utf-8"))
        if meta.get("archive_sha256") == ARCHIVE_SHA and meta.get("policy") == POLICY and meta.get("arrays_sha256") == sha(data):
            return data, meta

    archive = folder / "got4.10c.tar.gz"
    if not archive.is_file() or sha(archive) != ARCHIVE_SHA:
        part = folder / ("download-" + uuid.uuid4().hex + ".part")
        progress({"phase": "tidal_download", "percent": 0})
        try:
            request = urllib.request.Request(URL, headers={"User-Agent": "Bathymetrix-AI Studio GOT4.10c"})
            with open_https(request, timeout=40, hosts={"earth.gsfc.nasa.gov"}) as response, part.open("wb") as output:
                expected = int(response.headers.get("Content-Length") or 0)
                done = 0
                while True:
                    if cancelled():
                        raise InterruptedError("Tide model download cancelled")
                    block = response.read(1024 * 1024)
                    if not block:
                        break
                    done += len(block)
                    if done > 64 * 1024 * 1024:
                        raise ValueError("Unexpected GOT archive size")
                    output.write(block)
                    progress({"phase": "tidal_download", "percent": 100 * done / expected if expected else None})
            if sha(part) != ARCHIVE_SHA:
                raise ValueError("GOT4.10c download checksum differs from the verified model")
            os.replace(part, archive)
        finally:
            if part.exists():
                part.unlink()

    arrays = {}
    members = {}
    progress({"phase": "tidal_prepare", "percent": 0})
    with tarfile.open(archive, "r:*") as source:
        for member in source:
            parts = Path(member.name).parts
            if member.isfile() and "grids_oceantide" in parts and Path(member.name).stem in CONSTITUENTS and member.name.endswith(".d"):
                members[Path(member.name).stem] = member
        if set(members) != set(CONSTITUENTS):
            raise ValueError("GOT ocean constituent set is incomplete")
        for i, key in enumerate(CONSTITUENTS, 1):
            if cancelled():
                raise InterruptedError("Tide model preparation cancelled")
            if members[key].size > 64 * 1024 * 1024:
                raise ValueError("Unexpected GOT member size")
            with source.extractfile(members[key]) as stream:
                lat, lon, a = parse_grid(stream)
            if "latitude" in arrays and (not np.array_equal(lat, arrays["latitude"]) or not np.array_equal(lon, arrays["longitude"])):
                raise ValueError("GOT constituent grids differ")
            arrays.update(latitude=lat, longitude=lon)
            arrays[key] = a
            progress({"phase": "tidal_prepare", "percent": 100 * i / len(CONSTITUENTS)})

    temp = folder / ("arrays-" + uuid.uuid4().hex + ".tmp")
    with temp.open("wb") as stream:
        np.savez_compressed(stream, **arrays)
    os.replace(temp, data)
    meta = {
        "schema": 1,
        "model": "NASA GOT4.10c",
        "url": URL,
        "archive_sha256": ARCHIVE_SHA,
        "arrays_sha256": sha(data),
        "policy": POLICY,
        "units": "m",
        "source_format": "NASA GOT ASCII .d",
        "grid_degrees": 0.5,
        "constituents": list(CONSTITUENTS),
        "estimated_tidal_datums": True,
        "geoid_transformation": "not computed; zero additional geoid shift applied between MSL and EGM2008",
        "missing_data": "preserved as NaN;finite zero amplitudes retained;coastal search up to 4 cells;no missing-coverage zero substitute",
    }
    _json(manifest, meta)
    return data, meta


class TideModel:
    def __init__(self, path, meta):
        with np.load(path, allow_pickle=False) as data:
            self.arrays = {key: data[key].copy() for key in data.files}
        self.meta = meta
        self.lat = self.arrays["latitude"]
        self.lon = self.arrays["longitude"]

    def shift_to_msl(self, datum, lon, lat):
        if not (-90 <= lat <= 90 and np.isfinite([lat, lon]).all()):
            raise ValueError("Invalid tidal sample location")
        r = min(len(self.lat) - 1, int(np.searchsorted(self.lat, lat)))
        c = min(len(self.lon) - 1, int(np.searchsorted(self.lon, lon % 360)))
        values = {}
        radius_used = 0
        for key in CONSTITUENTS:
            a = self.arrays[key]
            value = a[r, c]
            if not np.isfinite(value):
                for radius in range(1, 5):
                    rs = np.arange(max(0, r - radius), min(len(self.lat), r + radius + 1))
                    cs = np.arange(c - radius, c + radius + 1) % len(self.lon)
                    block = a[np.ix_(rs, cs)]
                    wet = block[np.isfinite(block)]
                    if wet.size:
                        value = float(wet.mean())
                        radius_used = max(radius_used, radius)
                        break
                if not np.isfinite(value):
                    raise ValueError("tidal_model_no_coverage")
            values[key] = float(value)
        m2, s2, k1, o1 = (values[key] for key in ("m2", "s2", "k1", "o1"))
        total = sum(values.values())
        offsets = {
            "MSL": 0.0,
            "HAT": -total,
            "LAT": total,
            "MHWS": -(m2 + s2),
            "MLWS": m2 + s2,
            "MHWN": -abs(m2 - s2),
            "MLWN": abs(m2 - s2),
            "MLLW": m2 + s2 + k1 + o1,
        }
        if datum not in offsets:
            raise ValueError("Unsupported tidal datum")
        return -offsets[datum], {
            "tidal_grid_latitude": float(self.lat[r]),
            "tidal_grid_longitude": float(self.lon[c]),
            "tidal_fallback_radius_cells": radius_used,
            "tidal_quality": "V8 amplitude-based estimate; not official LAT/HAT determination",
        }


def prepare(spec, cancelled=lambda: False, progress=lambda e: None):
    policy = spec.get("datum_policy")
    if policy is None and "datum_code" not in spec:
        return None, {"policy": "legacy_same_reference_confirmation", "conversion": "none", "route": "legacy explicit same-reference confirmation"}
    if policy != POLICY:
        raise ValueError("Unknown vertical conversion policy; choose the source datum and review again")
    datum = spec.get("datum_code")
    if datum not in DATUMS:
        raise ValueError("Choose a supported source vertical datum")
    if spec.get("vertical_reference") and str(spec["vertical_reference"]).strip().upper() != datum:
        raise ValueError("Source vertical datum fields disagree; choose the source datum and review again")
    base = {"policy": POLICY, "source_datum": datum, "target_datum": "EGM2008", "additional_geoid_shift_m": 0.0}
    if datum == "EGM2008":
        return None, {**base, "working_datum": "EGM2008", "msl_egm2008_approximation": False, "geoid_shift_status": "not applicable; same reference", "conversion": "identity", "route": "EGM2008 → EGM2008; no datum shift", "output_reference": "EGM2008 geoid; signed elevation", "summary": "EGM2008 controls: no vertical datum shift is applied."}
    if not spec.get("msl_egm2008_approximation"):
        raise ValueError("Vertical datum policy parameters must be declared for this workflow")
    base.update(working_datum="MSL", msl_egm2008_approximation=True, geoid_shift_status="not applied", output_reference="MSL (GOT4.10c; no geoid transformation to EGM2008 applied)")
    if datum == "MSL":
        return None, {**base, "conversion": "msl_declared", "route": "MSL (user-declared vertical datum; no GOT4.10c tidal shift or geoid transformation applied)", "summary": "MSL controls: user-declared MSL datum; zero GOT4.10c tidal shift and no geoid transformation applied."}
    from .runtime_paths import cache_root
    model_dir = Path(spec.get("tidal_model_folder") or (cache_root() / "got410c"))
    data, model_meta = ensure_model(model_dir, cancelled=cancelled, progress=progress)
    return TideModel(data, model_meta), {
        **base,
        "conversion": "got410c_to_msl",
        "route": f"{datum} → MSL (GOT4.10c; no geoid transformation to EGM2008 applied)",
        "tidal_model": model_meta["model"],
        "tidal_model_sha256": model_meta["archive_sha256"],
        "summary": f"{datum} controls converted to MSL using NASA GOT4.10c constituent amplitudes; no geoid transformation to EGM2008 is applied.",
    }
