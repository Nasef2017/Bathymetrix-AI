# -*- coding: utf-8 -*-
"""
Studio OSW adapter delegating OSW math (find_knee_point, topological_clean_mask,
and algorithm defaults) to Bathymetrix-AI's core.processing.preprocess.
"""

import hashlib
import json
from enum import Enum
from pathlib import Path
import numpy as np
import rasterio
from rasterio.features import rasterize, shapes
from scipy import ndimage
from shapely.geometry import shape, mapping
from shapely.ops import transform, unary_union
from pyproj import CRS, Transformer

if __package__ and "." in __package__:
    from ..processing.preprocess import (
        find_knee_point,
        topological_clean_mask,
    )
else:
    from core.processing.preprocess import (
        find_knee_point,
        topological_clean_mask,
    )


class OswError(ValueError):
    pass


class Cancelled(OswError):
    pass


class Method(str, Enum):
    KNEE = "knee_point"
    TURBIDITY = "turbidity_aware"
    CLUSTERING = "spectral_clustering"
    PERCENTILE = "nir_percentile"
    MANUAL = "deep_reference"


METHODS = (
    {"number": 1, "id": "knee_point", "label": "Automated Knee-Point"},
    {"number": 2, "id": "turbidity_aware", "label": "Turbidity-Aware Thresholding"},
    {"number": 3, "id": "spectral_clustering", "label": "Spectral Clustering"},
    {"number": 4, "id": "nir_percentile", "label": "NIR Percentile"},
    {"number": 5, "id": "deep_reference", "label": "Manual Deep / Dark Reference"},
)


def _osw_defaults():
    """Retrieve OSW defaults dynamically from SDB_01_Preprocessing."""
    nir_perc = 10.0
    median_size = 5
    fill_holes = True
    try:
        try:
            from Bathymetrix_AI.qgis_interface.algorithms.SDB_01_Preprocessing import SDBPhase1Preprocessing
        except (ImportError, ValueError):
            from qgis_interface.algorithms.SDB_01_Preprocessing import SDBPhase1Preprocessing
        alg = SDBPhase1Preprocessing()
        alg.initAlgorithm()
        p_nir = alg.parameterDefinition("NIR_PERCENTILE_OSW")
        p_med = alg.parameterDefinition("OSW_MEDIAN_SIZE")
        p_fill = alg.parameterDefinition("FILL_INTERNAL_HOLES")
        if p_nir is not None:
            nir_perc = float(p_nir.defaultValue())
        if p_med is not None:
            median_size = int(p_med.defaultValue())
        if p_fill is not None:
            fill_holes = bool(p_fill.defaultValue())
    except Exception:
        pass
    return {
        "nir_percentile": nir_perc,
        "median_size": median_size,
        "fill_holes": fill_holes,
        "sigma_multiplier": 2.0,
        "ndti_percentile": 75.0,
        "ndti_epsilon": 1e-6,
        "clusters": 3,
        "cluster_n_init": 3,
        "cluster_max_samples": 15000,
        "random_seed": 42,
        "min_component_pixels": 50,
    }


def settings_fingerprint() -> str:
    return hashlib.sha256(json.dumps(_osw_defaults(), sort_keys=True).encode("utf-8")).hexdigest()


def check_cancel(cancelled):
    if cancelled():
        raise Cancelled("OSW processing cancelled")


def file_hash(path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for data in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(data)
    return digest.hexdigest()


def grid_of(src) -> dict:
    if src.crs is None:
        raise OswError("A declared raster CRS is required")
    if src.transform.determinant == 0:
        raise OswError("Invalid raster grid")
    return {
        "crs_wkt": src.crs.to_wkt(),
        "transform": list(src.transform)[:6],
        "width": src.width,
        "height": src.height,
    }


def read_band(spec, reference=None):
    if not isinstance(spec, dict) or "path" not in spec or "index" not in spec:
        raise OswError("Each band needs an explicit path and band index")
    with rasterio.open(spec["path"]) as src:
        index = spec["index"]
        if type(index) is not int or not 1 <= index <= src.count:
            raise OswError("Required source band is missing")
        grid = grid_of(src)
        if reference is not None and grid != reference:
            raise OswError("Band grids differ; prepare aligned monthly inputs first")
        if src.scales[index - 1] != 1 or src.offsets[index - 1] != 0:
            raise OswError("Source reflectance must already be decoded")
        data = src.read(index, masked=True).astype(np.float64).filled(np.nan)
        data[~np.isfinite(data)] = np.nan
    return data, grid, {"path": str(Path(spec["path"]).resolve()), "index": index, "sha256": file_hash(spec["path"])}


def _cleanup(mask, valid, cfg):
    result = mask & valid
    med_size = int(cfg["median_size"])
    if med_size > 1:
        result = ndimage.median_filter(result.astype(np.uint8), size=med_size) > 0
    if cfg["fill_holes"]:
        result = ndimage.binary_fill_holes(result)
    result &= valid
    result = topological_clean_mask(result.astype(bool), min_size=int(cfg["min_component_pixels"]))
    return result & valid


def scene_mask(scene, method, cancelled=lambda: False):
    if scene.get("quantity") != "surface_reflectance":
        raise OswError("Declare source reflectance inputs")
    method = Method(method)
    cfg = _osw_defaults()
    check_cancel(cancelled)

    bands = scene.get("bands") or {}
    receipts = {}
    blue, grid, receipts["blue"] = read_band(bands["blue"])
    green, _, receipts["green"] = read_band(bands["green"], grid)
    nir, _, receipts["nir"] = read_band(bands["nir"], grid)

    red = None
    if "red" in bands and bands["red"]:
        red, _, receipts["red"] = read_band(bands["red"], grid)

    if "domain" in bands and bands["domain"]:
        domain_arr, _, receipts["domain"] = read_band(bands["domain"], grid)
        domain = np.isfinite(domain_arr) & (domain_arr == 1)
    else:
        domain = np.ones_like(blue, dtype=bool)

    b = np.asarray(blue, dtype=np.float64)
    g = np.asarray(green, dtype=np.float64)
    n = np.asarray(nir, dtype=np.float64)
    valid = domain & np.isfinite(b) & np.isfinite(g) & np.isfinite(n) & (b > 0) & (g > 0)

    if method == Method.TURBIDITY:
        if red is None or np.shape(red) != b.shape:
            raise OswError("The selected method requires a Red band")
        red = np.asarray(red, dtype=np.float64)
        valid &= np.isfinite(red)
    if not valid.any():
        raise OswError("No usable pixels in the processing domain")

    notices = []
    if method == Method.MANUAL:
        ref = scene.get("deep_reference")
        if not ref:
            raise OswError("Manual Deep / Dark Reference requires a deep-water reference polygon")
        ref_geom = shape(ref)
        target_crs = CRS.from_wkt(grid["crs_wkt"])
        src_crs = CRS.from_epsg(4326)
        if target_crs != src_crs:
            ref_geom = transform(Transformer.from_crs(src_crs, target_crs, always_xy=True).transform, ref_geom)
        from affine import Affine
        deep_mask = rasterize(
            [(mapping(ref_geom), 1)],
            out_shape=b.shape,
            transform=Affine(*grid["transform"]),
            fill=0,
            dtype="uint8",
        ).astype(bool)
        deep = valid & deep_mask
        if deep.sum() < 5:
            raise OswError("Manual deep-water reference polygon contains fewer than 5 valid water pixels")
        bt = b[deep].mean() + cfg["sigma_multiplier"] * b[deep].std()
        gt = g[deep].mean() + cfg["sigma_multiplier"] * g[deep].std()
        mask = valid & ((b > bt) | (g > gt))
    elif method == Method.CLUSTERING:
        from sklearn.cluster import KMeans
        X = np.column_stack((b[valid], g[valid], n[valid]))
        if len(np.unique(X, axis=0)) < cfg["clusters"]:
            raise OswError("Insufficient spectral diversity for clustering")
        rng = np.random.RandomState(cfg["random_seed"])
        max_s = int(cfg["cluster_max_samples"])
        sample = X[rng.choice(len(X), max_s, replace=False)] if len(X) > max_s else X
        km = KMeans(n_clusters=int(cfg["clusters"]), n_init=int(cfg["cluster_n_init"]), random_state=int(cfg["random_seed"])).fit(sample)
        labels = km.predict(X)
        deep_id = int(np.argmin(km.cluster_centers_[:, 0] + km.cluster_centers_[:, 1]))
        mask = np.zeros(b.shape, dtype=bool)
        mask[valid] = labels != deep_id
    else:
        cutoff = (
            float(np.percentile(n[valid], cfg["nir_percentile"]))
            if method == Method.PERCENTILE
            else float(find_knee_point(n[valid & (n > 0)]))
        )
        deep = valid & (n <= cutoff)
        if method == Method.TURBIDITY:
            with np.errstate(divide="ignore", invalid="ignore"):
                ndti = (red - g) / (red + g + cfg["ndti_epsilon"])
            finite = deep & np.isfinite(ndti)
            if not finite.any():
                raise OswError("No usable turbidity reference sample")
            filtered = finite & (ndti <= np.percentile(ndti[finite], cfg["ndti_percentile"]))
            if filtered.sum() >= 10:
                deep = filtered
            else:
                notices.append("Used the initial deep-water reference sample")
        elif method == Method.KNEE and deep.sum() < 10:
            deep = valid.copy()
            notices.append("Used the full valid domain as the reference sample")
        if not deep.any():
            raise OswError("No usable deep-water reference sample")
        bt = b[deep].mean() + cfg["sigma_multiplier"] * b[deep].std()
        gt = g[deep].mean() + cfg["sigma_multiplier"] * g[deep].std()
        mask = valid & ((b > bt) | (g > gt))

    check_cancel(cancelled)
    mask = _cleanup(mask, valid, cfg)
    if not mask.any():
        raise OswError("No OSW polygon found with the selected method")

    info = {
        "method": method.value,
        "valid_pixels": int(valid.sum()),
        "osw_pixels": int(mask.sum()),
        "notices": notices,
    }
    return mask, grid, info, receipts


def polygon_from_mask(mask, grid):
    from affine import Affine
    geoms = [
        shape(g)
        for g, value in shapes(mask.astype(np.uint8), mask=mask, transform=Affine(*grid["transform"]), connectivity=4)
        if value == 1
    ]
    if not geoms:
        raise OswError("Empty polygon")
    geometry = unary_union(geoms)
    if not geometry.is_valid or geometry.geom_type not in ("Polygon", "MultiPolygon"):
        geometry = geometry.buffer(0)
    if geometry.is_empty or not geometry.is_valid or geometry.geom_type not in ("Polygon", "MultiPolygon"):
        raise OswError("Invalid generated polygon")
    return mapping(geometry)
