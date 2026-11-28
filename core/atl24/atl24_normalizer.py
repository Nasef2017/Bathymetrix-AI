# -*- coding: utf-8 -*-
"""
core/atl24/atl24_normalizer.py
Version-aware ATL24 schema normalization (v001 / v002 / v003 & SlideRule atl24x),
leap-second-aware GPS-to-UTC photon acquisition timestamps, and strict vertical-datum
preservation (EGM2008 orthometric vs ellipsoidal vs depth).
"""
from datetime import datetime, timezone
from typing import Dict, List, Tuple
import numpy as np
import pandas as pd


GPS_EPOCH_UTC = pd.Timestamp("1980-01-06T00:00:00Z")
BEAM_GROUPS = ("gt1l", "gt1r", "gt2l", "gt2r", "gt3l", "gt3r")

# Official IERS UTC leap seconds offset (GPS_seconds - UTC_seconds) indexed by
# effective GPS continuous second threshold (cumulative seconds since 1980-01-06 + leap_sec).
_LEAP_SECOND_UTC_DATES: List[Tuple[str, int]] = [
    ("1981-07-01T00:00:00Z", 1),
    ("1982-07-01T00:00:00Z", 2),
    ("1983-07-01T00:00:00Z", 3),
    ("1985-07-01T00:00:00Z", 4),
    ("1988-01-01T00:00:00Z", 5),
    ("1990-01-01T00:00:00Z", 6),
    ("1991-01-01T00:00:00Z", 7),
    ("1992-07-01T00:00:00Z", 8),
    ("1993-07-01T00:00:00Z", 9),
    ("1994-07-01T00:00:00Z", 10),
    ("1996-01-01T00:00:00Z", 11),
    ("1997-07-01T00:00:00Z", 12),
    ("1999-01-01T00:00:00Z", 13),
    ("2006-01-01T00:00:00Z", 14),
    ("2009-01-01T00:00:00Z", 15),
    ("2012-07-01T00:00:00Z", 16),
    ("2015-07-01T00:00:00Z", 17),
    ("2017-01-01T00:00:00Z", 18),
]

_LEAP_GPS_THRESHOLDS = np.array(
    [(pd.Timestamp(dt_str) - GPS_EPOCH_UTC).total_seconds() + leap for dt_str, leap in _LEAP_SECOND_UTC_DATES],
    dtype=np.float64,
)
_LEAP_OFFSETS = np.array([leap for _, leap in _LEAP_SECOND_UTC_DATES], dtype=np.int64)


def gps_seconds_to_utc(gps_seconds) -> pd.Series:
    """
    Convert continuous GPS seconds (since 1980-01-06T00:00:00Z) into leap-second-aware UTC
    timestamps with sub-second precision. Never fabricates missing/invalid inputs.
    """
    arr = np.asarray(gps_seconds, dtype=np.float64)
    out = pd.Series(pd.NaT, index=range(arr.shape[0]), dtype="datetime64[ns, UTC]")
    valid = np.isfinite(arr) & (arr >= 0.0) & (arr < 1e11)
    if not np.any(valid):
        return out

    v = arr[valid]
    step_idx = np.searchsorted(_LEAP_GPS_THRESHOLDS, v, side="right") - 1
    leaps = np.where(step_idx >= 0, _LEAP_OFFSETS[np.maximum(step_idx, 0)], 0).astype(np.float64)

    utc_sec = v - leaps
    sec_int = np.floor(utc_sec).astype(np.int64)
    nsec_rem = np.round((utc_sec - sec_int) * 1_000_000_000.0).astype(np.int64)
    # Carry rounding overflow cleanly (e.g. 999_999_999.9 -> +1s)
    carry = nsec_rem >= 1_000_000_000
    if np.any(carry):
        sec_int = np.where(carry, sec_int + 1, sec_int)
        nsec_rem = np.where(carry, nsec_rem - 1_000_000_000, nsec_rem)

    base_ns = np.int64(GPS_EPOCH_UTC.value)
    utc_ns = base_ns + (sec_int * np.int64(1_000_000_000)) + nsec_rem
    out.iloc[valid] = pd.to_datetime(utc_ns, unit="ns", utc=True)
    return out


def extract_sliderule_timestamps(df: pd.DataFrame) -> pd.Series:
    """
    Extract exact photon acquisition timestamps from a SlideRule GeoDataFrame/DataFrame.
    Inspects DatetimeIndex, numeric time_ns index, and time_ns/time columns BEFORE index reset.
    Returns NaT where unavailable (never substitutes current system time).
    """
    if df is None or len(df) == 0:
        return pd.Series([], dtype="datetime64[ns, UTC]")

    if "acq_datetime" in df.columns:
        ts = pd.to_datetime(df["acq_datetime"], errors="coerce", utc=True)
        return pd.Series(ts.values, index=df.index, dtype="datetime64[ns, UTC]")

    idx = df.index
    if isinstance(idx, pd.DatetimeIndex):
        idx_utc = idx.tz_localize("UTC") if idx.tz is None else idx.tz_convert("UTC")
        return pd.Series(idx_utc, index=df.index)

    if "time_ns" in df.columns:
        raw = pd.to_numeric(df["time_ns"], errors="coerce")
        ts = pd.to_datetime(raw, unit="ns", errors="coerce", utc=True)
        return pd.Series(ts.values, index=df.index, dtype="datetime64[ns, UTC]")

    # SlideRule often encodes Unix nanoseconds directly in the index named 'time_ns' or numeric integer index
    if getattr(idx, "name", None) in ("time_ns", "time") or pd.api.types.is_numeric_dtype(idx.dtype):
        vals = pd.to_numeric(pd.Series(idx, index=df.index), errors="coerce")
        finite = vals.dropna()
        if len(finite) > 0:
            med = float(finite.abs().median())
            if med >= 1e16:
                ts = pd.to_datetime(vals, unit="ns", errors="coerce", utc=True)
                return pd.Series(ts.values, index=df.index, dtype="datetime64[ns, UTC]")
            if med >= 1e13:
                ts = pd.to_datetime(vals, unit="us", errors="coerce", utc=True)
                return pd.Series(ts.values, index=df.index, dtype="datetime64[ns, UTC]")
            if getattr(idx, "name", None) == "time" and med >= 1e9:
                ts = pd.to_datetime(vals, unit="s", errors="coerce", utc=True)
                return pd.Series(ts.values, index=df.index, dtype="datetime64[ns, UTC]")

    if "time" in df.columns:
        col = df["time"]
        if pd.api.types.is_numeric_dtype(col.dtype):
            vals = pd.to_numeric(col, errors="coerce")
            finite = vals.dropna()
            unit = "ns" if (len(finite) > 0 and float(finite.abs().median()) >= 1e15) else "s"
            ts = pd.to_datetime(vals, unit=unit, errors="coerce", utc=True)
        else:
            ts = pd.to_datetime(col, errors="coerce", utc=True)
        return pd.Series(ts.values, index=df.index, dtype="datetime64[ns, UTC]")

    return pd.Series(pd.NaT, index=df.index, dtype="datetime64[ns, UTC]")


CLASS_LABEL_TO_INT = {
    "unclassified": 0,
    "other": 1,
    "idk": 1,
    "ground": 2,
    "bathymetry": 40,
    "sea_surface": 41,
}


def compute_instantaneous_water_depth(surface_h: np.ndarray, ortho_h: np.ndarray) -> np.ndarray:
    """
    Compute instantaneous water depth strictly as:
        water_depth = surface_h - ortho_h
    whenever both fields are finite. Never equates `-ortho_h` to water depth.
    """
    sh = np.asarray(surface_h, dtype=np.float64)
    oh = np.asarray(ortho_h, dtype=np.float64)
    valid = np.isfinite(sh) & np.isfinite(oh)
    depth = np.full(oh.shape, np.nan, dtype=np.float64)
    depth[valid] = sh[valid] - oh[valid]
    return depth


def normalize_atl24_dataframe(
    df: pd.DataFrame,
    *,
    provider_name: str,
    requested_release: str,
    actual_release: str,
    collection_id: str = "",
    granule_id: str = "",
    retrieved_utc: str = "",
) -> pd.DataFrame:
    """
    Standardize provider DataFrames (SlideRule GeoDataFrame or NASA Earthdata HDF5) into a
    unified schema with mandatory UTC photon acquisition timestamp attributes (`acq_datetime`,
    `acq_date`, `acq_year`, `acq_month`) placed cleanly at the front of the output table.
    """
    if df is None or len(df) == 0:
        return pd.DataFrame()

    out = df.copy()

    # Map SlideRule/HDF5 class_ph strings if needed (handles pandas 2 object and pandas 3 StringDtype)
    if "class_ph" in out.columns and not pd.api.types.is_numeric_dtype(out["class_ph"].dtype):
        out["class_ph"] = (
            out["class_ph"]
            .astype(str)
            .str.strip()
            .str.lower()
            .map(lambda v: CLASS_LABEL_TO_INT.get(v, v))
        )
        out["class_ph"] = pd.to_numeric(out["class_ph"], errors="coerce").fillna(-1).astype(int)

    if "beam" not in out.columns and "spot" in out.columns:
        out["beam"] = out["spot"].astype(str)

    # Vertical quantity: water_depth = surface_h - ortho_h (EGM2008 ortho_h kept untouched)
    if "surface_h" in out.columns and "ortho_h" in out.columns:
        out["water_depth"] = compute_instantaneous_water_depth(out["surface_h"].values, out["ortho_h"].values)
    elif "water_depth" not in out.columns:
        out["water_depth"] = np.nan

    # Derive mandatory photon-level UTC acquisition timestamp WITHOUT fabricating missing dates
    if "acq_datetime" in out.columns:
        acq_dt = pd.to_datetime(out["acq_datetime"], errors="coerce", utc=True)
    elif "gps_seconds" in out.columns:
        acq_dt = gps_seconds_to_utc(out["gps_seconds"].values)
        acq_dt.index = out.index
    elif "atlas_sdp_gps_epoch" in out.columns and "delta_time" in out.columns:
        ep = pd.to_numeric(out["atlas_sdp_gps_epoch"], errors="coerce").values
        dt = pd.to_numeric(out["delta_time"], errors="coerce").values
        acq_dt = gps_seconds_to_utc(ep + dt)
        acq_dt.index = out.index
    else:
        acq_dt = extract_sliderule_timestamps(out)

    out["acq_datetime"] = pd.Series(acq_dt.values, index=out.index, dtype="datetime64[ns, UTC]")
    out["acq_date"] = out["acq_datetime"].dt.date.where(out["acq_datetime"].notna(), None)
    out["acq_year"] = out["acq_datetime"].dt.year.astype("Int64")
    out["acq_month"] = out["acq_datetime"].dt.month.astype("Int64")
    # Preserve backward-compatible 'year' integer column if downstream tools read 'year'
    out["year"] = out["acq_year"]

    # Provenance & scientific reproducibility columns (retrieved timestamp is strictly separate)
    ret_ts = retrieved_utc or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out["provider"] = provider_name
    out["req_rel"] = requested_release
    out["act_rel"] = actual_release
    if "collection" not in out.columns:
        out["collection"] = collection_id
    if "granule_id" not in out.columns:
        out["granule_id"] = granule_id
    out["retrieved"] = ret_ts
    out["vdatum"] = "EGM2008"

    # Drop nested array/dict columns incompatible with QGIS vector layers
    drop_cols = []
    for col in out.columns:
        if col in ("geometry", "acq_datetime", "acq_date"):
            continue
        non_null = out[col].dropna()
        if len(non_null) > 0 and isinstance(non_null.iloc[0], (list, dict, np.ndarray)):
            drop_cols.append(col)
    if drop_cols:
        out = out.drop(columns=drop_cols)

    return out
