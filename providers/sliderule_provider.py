# -*- coding: utf-8 -*-
"""
providers/sliderule_provider.py
SlideRule Earth ATL24 / ATL03 / ATL06 provider preserving existing scientific endpoints
while integrating GitHub Device Flow & PAT JWT authentication.
"""
from datetime import datetime, timezone
import os
import sys
from typing import Any, Dict, List
import pandas as pd

from qgis.core import QgsProcessingException

from .base_atl24_provider import ATL24FetchResult, BaseATL24Provider
from .sliderule_compat import (
    bind_global_sliderule_session,
    check_sliderule_version_compatibility,
    classify_sliderule_error,
    create_sliderule_session,
    get_sliderule_client_version,
    sanitize_sliderule_text,
)

try:
    from ..authentication import SlideRuleAuthError, get_auth_manager
    from ..authentication.sliderule_auth_manager import apply_jwt_to_sliderule_session
    from ..core.atl24.atl24_diagnostics import log_technical
    from ..core.atl24.atl24_normalizer import extract_sliderule_timestamps, normalize_atl24_dataframe
    from ..core.atl24.aoi_utils import filter_dataframe_by_aoi_geometry
except (ImportError, ValueError):
    from authentication import SlideRuleAuthError, get_auth_manager
    from authentication.sliderule_auth_manager import apply_jwt_to_sliderule_session
    from core.atl24.atl24_diagnostics import log_technical
    from core.atl24.atl24_normalizer import extract_sliderule_timestamps, normalize_atl24_dataframe
    from core.atl24.aoi_utils import filter_dataframe_by_aoi_geometry


SLIDERULE_SUPPORTED_ATL24_RELEASE = "003"


class SlideRuleProvider(BaseATL24Provider):
    provider_id = "sliderule"
    display_name = "SlideRule Earth (NASA Earthdata / NSIDC)"

    def available_releases(self) -> List[str]:
        # SlideRule Earth atl24x currently indexes the latest server-hosted ATL24 release (v003).
        return [SLIDERULE_SUPPORTED_ATL24_RELEASE]

    def fetch(
        self,
        *,
        aoi_info: Dict[str, Any],
        scenario: int,
        t0_utc: pd.Timestamp,
        t1_utc: pd.Timestamp,
        use_conf: bool,
        conf_threshold: float,
        requested_release: str,
        rgt: int = 0,
        cycle: int = 0,
        beam: str = "",
        temp_dir: str = "",
        feedback=None,
    ) -> ATL24FetchResult:
        try:
            from sliderule import sliderule as sr
        except (ImportError, OSError) as imp_err:
            raise QgsProcessingException(f"The 'sliderule' library is not usable: {imp_err}") from None

        req_rel = (requested_release or "latest").strip().lower()
        if req_rel not in ("latest", SLIDERULE_SUPPORTED_ATL24_RELEASE, "auto"):
            raise QgsProcessingException(
                f"SlideRule Earth (NASA Earthdata / NSIDC) does not support explicit ATL24 Release '{requested_release}'. "
                f"SlideRule currently serves ATL24 Release {SLIDERULE_SUPPORTED_ATL24_RELEASE} only. "
                "Please select 'Latest Available Release' or '003'."
            )

        auth_mgr = get_auth_manager()
        try:
            session_data = auth_mgr.ensure_fresh_session()
        except SlideRuleAuthError as auth_err:
            raise QgsProcessingException(sanitize_sliderule_text(auth_err)) from None

        if session_data is None:
            env_pat = os.environ.get("SLIDERULE_GITHUB_TOKEN", "").strip()
            if env_pat:
                if feedback:
                    feedback.pushInfo("Authenticating headless SlideRule session via SLIDERULE_GITHUB_TOKEN...")
                try:
                    session_data = auth_mgr.authenticate_with_pat_sync(env_pat, persist=False)
                except SlideRuleAuthError as auth_err:
                    raise QgsProcessingException(sanitize_sliderule_text(auth_err)) from None
            else:
                raise QgsProcessingException(
                    "Please sign in with GitHub to access SlideRule Earth. "
                    "Open the ICESat-2 Downloader dialog to sign in, or set SLIDERULE_GITHUB_TOKEN for headless runs."
                )

        sr_client_ver = get_sliderule_client_version(sr)
        if feedback and sr_client_ver:
            feedback.pushInfo(f"Using SlideRule Python client v{sr_client_ver}")
        ver_status, ver_warning = check_sliderule_version_compatibility(sr_client_ver)
        if ver_warning:
            log_technical(ver_warning, warning=True)
            if feedback:
                if hasattr(feedback, "pushWarning") and ver_status in ("below_minimum", "above_verified", "unknown"):
                    feedback.pushWarning(ver_warning)
                else:
                    feedback.pushInfo(ver_warning)

        server_client_info = ""
        try:
            session_obj = create_sliderule_session(
                sr,
                domain="slideruleearth.io",
                cluster="sliderule",
                verbose=False,
                rethrow=True,
                ssl_verify=True,
            )
            apply_jwt_to_sliderule_session(session_obj, session_data)
            bind_global_sliderule_session(session_obj)
            ver_info = sr.get_version(session=session_obj)
            if isinstance(ver_info, dict) and "server" in ver_info:
                server_client_info = str(ver_info["server"].get("version") or "")
            sr.check_version(session=session_obj)
        except Exception as exc:
            err_msg = sanitize_sliderule_text(exc)
            err_kind = classify_sliderule_error(exc)
            log_technical(f"SlideRule initialization check detail: {err_msg}", warning=True)
            if err_kind == "auth_expired":
                auth_mgr.invalidate_session(clear_persistent=False)
                raise QgsProcessingException("Your SlideRule session has expired. Please sign in again.") from None
            if err_kind == "auth_rejected":
                raise QgsProcessingException(
                    "SlideRule Earth rejected authorization (HTTP 403). Verify your GitHub authorization and retry."
                ) from None
            if feedback:
                feedback.pushInfo(f"SlideRule server version notice: {err_msg}")

        aoi_poly = aoi_info["sliderule_poly"]
        parms: Dict[str, Any] = {"poly": aoi_poly}
        if rgt and int(rgt) > 0:
            parms["rgt"] = int(rgt)
        if cycle and int(cycle) > 0:
            parms["cycle"] = int(cycle)
        if beam and str(beam).strip():
            parms["beams"] = str(beam).strip()

        api_endpoint = "atl24x"
        if scenario in (0, 1, 6):
            api_endpoint = "atl24x"
        elif scenario == 2:
            api_endpoint = "atl24x"
            parms.setdefault("atl24", {})["class_ph"] = ["bathymetry", "sea_surface"]
        elif scenario == 3:
            api_endpoint = "atl03x"
            parms["cnf"] = -1
            parms["srt"] = 0
        elif scenario == 4:
            api_endpoint = "atl03x"
            parms["cnf"] = -1
            parms["srt"] = 0
            parms["yapc"] = {"score": 0, "knn": 0}
        elif scenario == 5:
            api_endpoint = "atl06x"
            parms["srt"] = 3
            parms["len"] = 40
            parms["res"] = 20

        if use_conf and "atl24" in api_endpoint:
            parms.setdefault("atl24", {})["confidence_threshold"] = float(conf_threshold)
            if "class_ph" not in parms["atl24"]:
                parms["atl24"]["class_ph"] = ["bathymetry"] if scenario == 6 else ["bathymetry", "sea_surface", "unclassified"]

        chunks = []
        current_start = t0_utc
        while current_start <= t1_utc:
            year = current_start.year
            current_end = min(pd.to_datetime(f"{year}-12-31T23:59:59Z", utc=True), t1_utc)
            chunks.append((current_start, current_end))
            current_start = pd.to_datetime(f"{year + 1}-01-01T00:00:00Z", utc=True)

        try:
            from sliderule import earthdata as sr_earthdata
        except ImportError:
            sr_earthdata = None

        short_name = "ATL24" if "atl24" in api_endpoint else ("ATL06" if "atl06" in api_endpoint else "ATL03")
        gdfs_list = []
        matched_granule_count = 0

        for idx, (start_chunk, end_chunk) in enumerate(chunks):
            try:
                from Bathymetrix_AI.core.execution_control import check_execution_checkpoint as _chk_cp
            except (ImportError, ValueError):
                from core.execution_control import check_execution_checkpoint as _chk_cp
            try:
                _chk_cp(feedback, f"SlideRule ATL24 · Chunk {idx+1}/{len(chunks)}")
            except InterruptedError:
                break
            if feedback and feedback.isCanceled():
                break
            chunk_t0_str = start_chunk.strftime("%Y-%m-%dT%H:%M:%SZ")
            chunk_t1_str = end_chunk.strftime("%Y-%m-%dT%H:%M:%SZ")

            if sr_earthdata is not None:
                if feedback:
                    feedback.pushInfo(f"[{idx+1}/{len(chunks)}] Checking SlideRule CMR index ({start_chunk:%Y-%m-%d} -> {end_chunk:%Y-%m-%d})...")
                try:
                    granules = sr_earthdata.cmr(
                        short_name=short_name,
                        polygon=aoi_poly,
                        time_start=chunk_t0_str,
                        time_end=chunk_t1_str,
                    )
                    if not granules:
                        if feedback:
                            feedback.pushInfo(" -> No granules in this chunk. Skipping.")
                        continue
                    matched_granule_count += len(granules)
                    if feedback:
                        feedback.pushInfo(f" -> Found {len(granules)} granules. Requesting {api_endpoint}...")
                except Exception as cmr_err:
                    log_technical(f"SlideRule CMR index warning: {sanitize_sliderule_text(cmr_err)}", warning=True)
                    if classify_sliderule_error(cmr_err) == "auth_expired":
                        auth_mgr.invalidate_session(clear_persistent=False)
                        raise QgsProcessingException("Your SlideRule session has expired. Please sign in again.") from None

            chunk_parms = dict(parms)
            chunk_parms["t0"] = chunk_t0_str
            chunk_parms["t1"] = chunk_t1_str
            chunk_path = os.path.join(temp_dir, f"sr_chunk_{idx}_{start_chunk:%Y%m%d}.parquet")
            if os.path.exists(chunk_path):
                try:
                    os.remove(chunk_path)
                except OSError:
                    pass
            chunk_parms["output"] = {"path": chunk_path, "format": "geoparquet", "open_on_complete": False}

            try:
                gdf_chunk_path = sr.run(api_endpoint, chunk_parms, session=session_obj)
                if gdf_chunk_path and os.path.exists(gdf_chunk_path):
                    import pyarrow.parquet as pq
                    import shapely
                    table = pq.read_table(gdf_chunk_path)
                    if table.num_rows > 0:
                        df_chunk = table.to_pandas()
                        # Preserve true photon acquisition timestamp BEFORE any index reset, concat, or AOI clip
                        df_chunk["acq_datetime"] = extract_sliderule_timestamps(df_chunk)
                        df_chunk = df_chunk.reset_index(drop=True)
                        if "geometry" in df_chunk.columns:
                            df_chunk["geometry"] = shapely.from_wkb(df_chunk["geometry"])
                            df_chunk["lon"] = df_chunk["geometry"].apply(lambda g: float(g.x) if g is not None else float("nan"))
                            df_chunk["lat"] = df_chunk["geometry"].apply(lambda g: float(g.y) if g is not None else float("nan"))
                        if feedback:
                            feedback.pushInfo(f" -> Retrieved {len(df_chunk)} points.")
                        gdfs_list.append(df_chunk)
            except Exception as exc:
                err_str = sanitize_sliderule_text(exc)
                err_kind = classify_sliderule_error(exc)
                log_technical(f"SlideRule query error ({api_endpoint}): {err_str}", warning=True)
                if err_kind == "auth_expired":
                    auth_mgr.invalidate_session(clear_persistent=False)
                    raise QgsProcessingException("Your SlideRule session has expired. Please sign in again.") from None
                if err_kind == "auth_rejected":
                    raise QgsProcessingException("SlideRule rejected authorization (HTTP 403). Verify GitHub permissions.") from None
                if err_kind == "server_unavailable":
                    if feedback:
                        feedback.reportError("Authentication succeeded, but SlideRule data service is temporarily unavailable.")
                    raise QgsProcessingException("Authentication was successful, but the SlideRule data service is currently unavailable.") from None
                if feedback:
                    feedback.pushInfo(f" -> SlideRule chunk warning: {err_str}")
            finally:
                if os.path.exists(chunk_path):
                    try:
                        os.remove(chunk_path)
                    except OSError:
                        pass

        df_raw = pd.concat(gdfs_list) if gdfs_list else pd.DataFrame()
        bbox_count = len(df_raw)
        df_clipped = filter_dataframe_by_aoi_geometry(df_raw, aoi_info.get("geometry"))
        retrieved_ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        df_norm = normalize_atl24_dataframe(
            df_clipped,
            provider_name="SlideRule Earth (NASA Earthdata / NSIDC)",
            requested_release=requested_release,
            actual_release=SLIDERULE_SUPPORTED_ATL24_RELEASE,
            collection_id="SlideRule atl24x" + (f" ({server_client_info})" if server_client_info else ""),
            retrieved_utc=retrieved_ts,
        )
        return ATL24FetchResult(
            dataframe=df_norm,
            metadata={
                "provider": "SlideRule Earth (NASA Earthdata / NSIDC)",
                "requested_release": requested_release,
                "actual_release": SLIDERULE_SUPPORTED_ATL24_RELEASE,
                "collection_id": f"{api_endpoint} (server {server_client_info})" if server_client_info else api_endpoint,
                "granule_count": matched_granule_count,
                "bbox_point_count": bbox_count,
                "retrieved_utc": retrieved_ts,
            },
        )
