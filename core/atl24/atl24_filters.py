# -*- coding: utf-8 -*-
"""
core/atl24/atl24_filters.py
Unified scientific filtering for SlideRule and NASA Earthdata ATL24 retrievals.
Preserves exact Scenario 0..6 semantics, class_ph == 40 bathymetry selection,
optional ATL24 confidence threshold (0.0..1.0), RGT/Cycle sentinels, beam,
and strict photon acquisition timestamp validation within [t0_utc, t1_utc].
"""
from typing import Dict, Optional
import numpy as np
import pandas as pd


def normalize_track_filter(value: Optional[int]) -> Optional[int]:
    """Treat None or non-positive sentinel values as unrestricted; positive int restricts."""
    if value is None:
        return None
    try:
        ival = int(value)
        return ival if ival > 0 else None
    except (TypeError, ValueError):
        return None


def normalize_beam_filter(value: Optional[str]) -> Optional[str]:
    if not value or not str(value).strip():
        return None
    return str(value).strip().lower()


def filter_atl24_dataframe(
    df: pd.DataFrame,
    *,
    scenario: int,
    use_conf: bool,
    conf_threshold: float,
    t0_utc: pd.Timestamp,
    t1_utc: pd.Timestamp,
    rgt: Optional[int] = None,
    cycle: Optional[int] = None,
    beam: Optional[str] = None,
    stats_out: Optional[Dict[str, int]] = None,
) -> pd.DataFrame:
    """
    Apply shared scientific filters and strict acquisition-timestamp interval validation.
    Counts missing/invalid and out-of-range timestamps cleanly without fabricating values.
    """
    if df is None or len(df) == 0:
        if stats_out is not None:
            stats_out.update({"missing_invalid_ts": 0, "out_of_range_ts": 0})
        return pd.DataFrame()

    out = df.copy()
    mask = np.ones(len(out), dtype=bool)

    if "class_ph" in out.columns and scenario in (2, 6):
        cp = pd.to_numeric(out["class_ph"], errors="coerce").fillna(-1).astype(int).values
        if scenario == 2:
            mask &= np.isin(cp, [40, 41])
        elif scenario == 6:
            mask &= (cp == 40)

    if use_conf and "confidence" in out.columns:
        cf = pd.to_numeric(out["confidence"], errors="coerce").values
        mask &= np.isfinite(cf) & (cf >= float(conf_threshold))

    rgt_norm = normalize_track_filter(rgt)
    if rgt_norm is not None and "rgt" in out.columns:
        rgt_arr = pd.to_numeric(out["rgt"], errors="coerce").fillna(-1).astype(int).values
        mask &= (rgt_arr == rgt_norm)

    cyc_norm = normalize_track_filter(cycle)
    if cyc_norm is not None and "cycle" in out.columns:
        cyc_arr = pd.to_numeric(out["cycle"], errors="coerce").fillna(-1).astype(int).values
        mask &= (cyc_arr == cyc_norm)

    beam_norm = normalize_beam_filter(beam)
    if beam_norm is not None and "beam" in out.columns:
        b_arr = out["beam"].astype(str).str.strip().str.lower().values
        mask &= (b_arr == beam_norm)

    out = out.loc[mask].copy()
    if len(out) == 0:
        if stats_out is not None:
            stats_out.update({"missing_invalid_ts": 0, "out_of_range_ts": 0})
        return out

    # Strict acquisition-timestamp validation on `acq_datetime` (never fabricated)
    if "acq_datetime" in out.columns:
        ts = pd.to_datetime(out["acq_datetime"], errors="coerce", utc=True)
    elif isinstance(out.index, pd.DatetimeIndex):
        ts = pd.Series(
            out.index.tz_localize("UTC") if out.index.tz is None else out.index.tz_convert("UTC"),
            index=out.index,
        )
    else:
        ts = pd.Series(pd.NaT, index=out.index, dtype="datetime64[ns, UTC]")

    valid_ts = ts.notna()
    missing_invalid_count = int((~valid_ts).sum())

    t0_val = t0_utc if t0_utc.tzinfo is not None else t0_utc.tz_localize("UTC")
    t1_val = t1_utc if t1_utc.tzinfo is not None else t1_utc.tz_localize("UTC")
    in_range = valid_ts & (ts >= t0_val) & (ts <= t1_val)
    out_of_range_count = int((valid_ts & (~in_range)).sum())

    if stats_out is not None:
        stats_out["missing_invalid_ts"] = missing_invalid_count
        stats_out["out_of_range_ts"] = out_of_range_count

    return out.loc[in_range].copy()
