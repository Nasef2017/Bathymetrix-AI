# -*- coding: utf-8 -*-
"""
core/atl24/atl24_diagnostics.py
Sanitized provenance, spatial diagnostics, and photon acquisition-timestamp validation summary.
"""
from typing import TYPE_CHECKING, Any, Dict, Optional

if TYPE_CHECKING:
    import pandas as pd

try:
    from qgis.core import Qgis, QgsMessageLog
except ImportError:
    Qgis = None
    QgsMessageLog = None


def log_technical(message: str, warning: bool = False) -> None:
    if QgsMessageLog is not None and Qgis is not None:
        lvl = getattr(Qgis, "Warning", 1) if warning else getattr(Qgis, "Info", 0)
        QgsMessageLog.logMessage(message, "Bathymetrix-AI", lvl)


def push_provenance_summary(
    feedback,
    meta: Dict[str, Any],
    df: Optional["pd.DataFrame"],
    ts_stats: Optional[Dict[str, int]] = None,
) -> None:
    """Emit complete reproducibility and acquisition-timestamp verification summary."""
    import pandas as pd
    ts_stats = ts_stats or {}
    missing_cnt = int(ts_stats.get("missing_invalid_ts", 0))
    out_range_cnt = int(ts_stats.get("out_of_range_ts", 0))

    feedback.pushInfo("=" * 72)
    feedback.pushInfo("BATHYMETRIX-AI — ATL24 RETRIEVAL PROVENANCE & TIMESTAMP SUMMARY")
    feedback.pushInfo(f"  • Provider                   : {meta.get('provider', 'Unknown')}")
    feedback.pushInfo(f"  • Requested Release          : {meta.get('requested_release', 'N/A')}")
    feedback.pushInfo(f"  • Actual Release             : {meta.get('actual_release', 'N/A')}")
    if meta.get("collection_id"):
        feedback.pushInfo(f"  • Collection Concept         : {meta['collection_id']}")
    if meta.get("cmr_provider"):
        feedback.pushInfo(f"  • CMR Provider               : {meta['cmr_provider']}")
    if meta.get("granule_count") is not None:
        feedback.pushInfo(f"  • Matched Granules           : {meta['granule_count']}")
    if meta.get("bbox_point_count") is not None and df is not None:
        feedback.pushInfo(
            f"  • Spatial Filtering          : AOI bbox={meta['bbox_point_count']:,} pts -> "
            f"strict AOI polygon={len(df):,} pts"
        )
    feedback.pushInfo("  • Vertical Reference         : ortho_h referenced to EGM2008 geoid (unshifted)")

    if df is not None and len(df) > 0 and "acq_datetime" in df.columns:
        valid_dt = pd.to_datetime(df["acq_datetime"], errors="coerce", utc=True).dropna()
        if len(valid_dt) > 0:
            earliest = valid_dt.min().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3] + " UTC"
            latest = valid_dt.max().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3] + " UTC"
            uniq_dates = int(valid_dt.dt.date.nunique())
            yr_counts = valid_dt.dt.year.value_counts().sort_index().to_dict()
            yr_str = ", ".join(f"{int(y)}: {int(c):,}" for y, c in yr_counts.items())
            feedback.pushInfo(f"  • Earliest acquisition time  : {earliest}")
            feedback.pushInfo(f"  • Latest acquisition time    : {latest}")
            feedback.pushInfo(f"  • Unique acquisition dates   : {uniq_dates}")
            feedback.pushInfo(f"  • Observations per year      : {yr_str}")

    feedback.pushInfo(f"  • Missing/invalid timestamps : {missing_cnt}")
    if out_range_cnt > 0:
        feedback.pushInfo(f"  • Outside temporal window    : {out_range_cnt} excluded")
    feedback.pushInfo(f"  • Data retrieval timestamp   : {meta.get('retrieved_utc', '')} (download metadata)")
    feedback.pushInfo(
        "  • Dataset Citation           : Magruder et al. (2026), ATLAS/ICESat-2 L3A Along Track Coastal and "
        "Nearshore Bathymetry, Version 3, NSIDC DAAC, https://doi.org/10.5067/ATLAS/ATL24.003"
    )
    feedback.pushInfo(
        "  • Platform Citation          : Shean et al. (2023), SlideRule, JOSS, https://doi.org/10.21105/joss.04982"
    )
    feedback.pushInfo("=" * 72)
