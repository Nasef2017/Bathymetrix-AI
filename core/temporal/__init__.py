"""
Bathymetrix-AI Temporal Intelligence Core Package
"""

import importlib

_EXPORT_MODULES = {
    "TemporalDataScanner": ".data_scanner",
    "TemporalSDBRunner": ".temporal_sdb_runner",
    "BenthicVegetationClassifier": ".benthic_classifier",
    "ShorelineDynamicsTracker": ".shoreline_tracker",
    "TemporalAnalyticsEngine": ".temporal_analytics",
    "TemporalReportGenerator": ".temporal_reporting",
}

__all__ = [
    "TemporalDataScanner",
    "TemporalSDBRunner",
    "BenthicVegetationClassifier",
    "ShorelineDynamicsTracker",
    "TemporalAnalyticsEngine",
    "TemporalReportGenerator",
]


def __getattr__(name: str):
    mod_name = _EXPORT_MODULES.get(name)
    if mod_name is not None:
        mod = importlib.import_module(mod_name, __name__)
        return getattr(mod, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__():
    return sorted(set(globals()) | set(__all__))
