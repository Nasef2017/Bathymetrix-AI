# -*- coding: utf-8 -*-
"""
core/stac package
Satellite Imagery Downloader, Reflectance Normalizer, and Temporal Median Compositor.
Supports Sentinel-2A, Landsat-8, and Landsat-9 via Element 84 Earth Search STAC.
Sentinel-2B and Sentinel-2C are strictly excluded.
"""

import importlib

_MODULE_EXPORTS = {
    ".stac_client": (
        "STACClient",
        "STACSearchError",
        "BAND_ASSET_MAP",
        "AUX_ASSET_MAP",
        "ORDERED_BAND_LIST",
        "LANDSAT_BAND_ASSET_MAP",
        "LANDSAT_AUX_ASSET_MAP",
        "LANDSAT_ORDERED_BAND_LIST",
        "ALLOWED_PLATFORMS",
        "DISALLOWED_PLATFORMS",
        "EARTH_SEARCH_ENDPOINT",
        "S2_COLLECTION_ID",
        "LANDSAT_COLLECTION_ID",
        "COLLECTION_ID",
        "calculate_polygon_coverage",
        "resolve_asset_for_band",
        "get_landsat_sas_token",
        "resolve_landsat_public_https_url",
    ),
    ".reflectance": (
        "normalize_surface_reflectance",
        "normalize_landsat_surface_reflectance",
        "normalize_sensor_reflectance",
        "resolve_reflectance_transform",
        "parse_processing_baseline",
    ),
    ".water_mask": (
        "create_water_mask",
        "decode_landsat_qa_pixel",
        "decode_landsat_qa_radsat",
        "decode_landsat_qa_aerosol",
        "compute_spectral_index",
        "compute_otsu_threshold",
    ),
    ".grid": (
        "build_target_grid",
        "read_raster_into_grid",
        "get_utm_epsg",
    ),
    ".processor": (
        "process_single_scene",
        "process_temporal_median_composite",
        "save_multiband_geotiff",
        "save_singleband_raster",
        "ProcessorError",
    ),
}

_EXPORT_MODULES = {
    symbol: module_path
    for module_path, symbols in _MODULE_EXPORTS.items()
    for symbol in symbols
}

__all__ = [
    "STACClient",
    "STACSearchError",
    "BAND_ASSET_MAP",
    "AUX_ASSET_MAP",
    "ORDERED_BAND_LIST",
    "LANDSAT_BAND_ASSET_MAP",
    "LANDSAT_AUX_ASSET_MAP",
    "LANDSAT_ORDERED_BAND_LIST",
    "ALLOWED_PLATFORMS",
    "DISALLOWED_PLATFORMS",
    "EARTH_SEARCH_ENDPOINT",
    "S2_COLLECTION_ID",
    "LANDSAT_COLLECTION_ID",
    "COLLECTION_ID",
    "calculate_polygon_coverage",
    "resolve_asset_for_band",
    "normalize_surface_reflectance",
    "normalize_landsat_surface_reflectance",
    "normalize_sensor_reflectance",
    "resolve_reflectance_transform",
    "parse_processing_baseline",
    "create_water_mask",
    "decode_landsat_qa_pixel",
    "decode_landsat_qa_radsat",
    "decode_landsat_qa_aerosol",
    "compute_spectral_index",
    "compute_otsu_threshold",
    "build_target_grid",
    "read_raster_into_grid",
    "get_utm_epsg",
    "process_single_scene",
    "process_temporal_median_composite",
    "save_multiband_geotiff",
    "save_singleband_raster",
    "ProcessorError",
]


def __getattr__(name: str):
    mod_name = _EXPORT_MODULES.get(name)
    if mod_name is not None:
        mod = importlib.import_module(mod_name, __name__)
        return getattr(mod, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__():
    return sorted(set(globals()) | set(__all__))
