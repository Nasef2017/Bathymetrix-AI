# -*- coding: utf-8 -*-
"""
core/stac package
Satellite Imagery Downloader, Reflectance Normalizer, and Temporal Median Compositor.
Supports Sentinel-2A, Landsat-8, and Landsat-9 via Element 84 Earth Search STAC.
Sentinel-2B and Sentinel-2C are strictly excluded.
"""

import importlib

_EXPORT_MODULES = {
    "STACClient": ".stac_client",
    "STACSearchError": ".stac_client",
    "BAND_ASSET_MAP": ".stac_client",
    "AUX_ASSET_MAP": ".stac_client",
    "ORDERED_BAND_LIST": ".stac_client",
    "LANDSAT_BAND_ASSET_MAP": ".stac_client",
    "LANDSAT_AUX_ASSET_MAP": ".stac_client",
    "LANDSAT_ORDERED_BAND_LIST": ".stac_client",
    "ALLOWED_PLATFORMS": ".stac_client",
    "DISALLOWED_PLATFORMS": ".stac_client",
    "EARTH_SEARCH_ENDPOINT": ".stac_client",
    "S2_COLLECTION_ID": ".stac_client",
    "LANDSAT_COLLECTION_ID": ".stac_client",
    "COLLECTION_ID": ".stac_client",
    "calculate_polygon_coverage": ".stac_client",
    "resolve_asset_for_band": ".stac_client",
    "get_landsat_sas_token": ".stac_client",
    "resolve_landsat_public_https_url": ".stac_client",
    "normalize_surface_reflectance": ".reflectance",
    "normalize_landsat_surface_reflectance": ".reflectance",
    "normalize_sensor_reflectance": ".reflectance",
    "resolve_reflectance_transform": ".reflectance",
    "parse_processing_baseline": ".reflectance",
    "create_water_mask": ".water_mask",
    "decode_landsat_qa_pixel": ".water_mask",
    "decode_landsat_qa_radsat": ".water_mask",
    "decode_landsat_qa_aerosol": ".water_mask",
    "compute_spectral_index": ".water_mask",
    "compute_otsu_threshold": ".water_mask",
    "build_target_grid": ".grid",
    "read_raster_into_grid": ".grid",
    "get_utm_epsg": ".grid",
    "process_single_scene": ".processor",
    "process_temporal_median_composite": ".processor",
    "save_multiband_geotiff": ".processor",
    "save_singleband_raster": ".processor",
    "ProcessorError": ".processor",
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
