"""
Bathymetrix-AI: Bathymetric Surface Cleaning & Spatial Outlier Detection
Independent, morphology-aware spatial cleaning and outlier detection package.
"""

import importlib

_EXPORT_MODULES = {
    "NeighborhoodConfig": ".neighborhood",
    "build_window_offsets": ".neighborhood",
    "compute_valid_mask": ".neighborhood",
    "apply_protection_mask": ".neighborhood",
    "METHOD_REGISTRY": ".detectors",
    "detect_outliers_tiled": ".detectors",
    "run_detector_on_array": ".detectors",
    "TREATMENT_MODES": ".treatment",
    "RECONSTRUCTION_METHODS": ".treatment",
    "apply_treatment_and_slope": ".treatment",
    "CleaningRunConfig": ".runner",
    "run_surface_cleaning": ".runner",
    "evaluate_against_reference": ".reporting_cleaning",
    "stratify_mbes_4zones": ".reporting_cleaning",
    "run_mbes_4zone_synthetic_benchmark": ".reporting_cleaning",
}

__all__ = list(_EXPORT_MODULES.keys())


def __getattr__(name: str):
    mod_name = _EXPORT_MODULES.get(name)
    if mod_name is not None:
        mod = importlib.import_module(mod_name, __name__)
        return getattr(mod, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__():
    return sorted(set(globals()) | set(__all__))
