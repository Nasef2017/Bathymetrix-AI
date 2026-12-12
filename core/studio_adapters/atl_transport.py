# -*- coding: utf-8 -*-
"""
Studio ICESat-2 ATL24 transport integrated with Bathymetrix-AI's shared
authentication.sliderule_auth_manager and providers.sliderule_compat.
"""

from pathlib import Path
import json
import os
import tempfile
import shutil
import uuid
import numpy as np

from .atl_heights import REFERENCE, finite
from .atl_times import from_dataframe
from .progress import report
from .providers import file_hash, json_atomic
from .runtime_paths import cache_root

if __package__ and __package__.count(".") >= 2:
    from ...authentication.sliderule_auth_manager import (
        SlideRuleAuthError,
        get_auth_manager,
        apply_jwt_to_sliderule_session,
    )
    from ...providers.sliderule_compat import (
        bind_global_sliderule_session,
        classify_sliderule_error,
        create_sliderule_session,
        sanitize_sliderule_text,
    )
else:
    from authentication.sliderule_auth_manager import (
        SlideRuleAuthError,
        get_auth_manager,
        apply_jwt_to_sliderule_session,
    )
    from providers.sliderule_compat import (
        bind_global_sliderule_session,
        classify_sliderule_error,
        create_sliderule_session,
        sanitize_sliderule_text,
    )


def _sliderule_client_and_session():
    import sliderule

    auth_mgr = get_auth_manager()
    try:
        session_data = auth_mgr.ensure_fresh_session()
    except SlideRuleAuthError as auth_err:
        raise ValueError(sanitize_sliderule_text(auth_err)) from None

    if session_data is None:
        env_pat = os.environ.get("SLIDERULE_GITHUB_TOKEN", "").strip()
        if env_pat:
            try:
                session_data = auth_mgr.authenticate_with_pat_sync(env_pat, persist=False)
            except SlideRuleAuthError as auth_err:
                raise ValueError(sanitize_sliderule_text(auth_err)) from None
        else:
            raise ValueError(
                "Sign in with GitHub in Step 4 (or in ICESat-2 Downloader) before querying SlideRule Earth ATL24."
            )

    session_obj = create_sliderule_session(
        sliderule,
        domain="slideruleearth.io",
        cluster="sliderule",
        verbose=False,
        rethrow=True,
        ssl_verify=True,
    )
    apply_jwt_to_sliderule_session(session_obj, session_data)
    bind_global_sliderule_session(session_obj)
    return sliderule, session_obj, auth_mgr


def _service_polygon(wgs84_geojson: dict):
    ring = list(wgs84_geojson["coordinates"][0])
    if len(ring) >= 3 and ring[0] != ring[-1]:
        ring.append(ring[0])
    coords = [{"lon": float(x), "lat": float(y)} for x, y in ring]
    return coords


class ATL24Transport:
    """Shared authenticated transport for the existing annual-request caller.

    Requests run in the Studio worker. Cancellation is acknowledged at request
    boundaries so no detached download can keep writing after the job finishes.
    Scientific parameters are supplied unchanged by providers.py.
    """

    def __init__(self, log=lambda message: None, cancelled=lambda: False):
        self.log = log
        self.cancelled = cancelled
        self._client = None

    def request(self, parameters, output):
        if self.cancelled():
            raise InterruptedError("ATL24 request cancelled")
        if self._client is None:
            self._client = _sliderule_client_and_session()
        sr, session_obj, auth_mgr = self._client
        folder = Path(output)
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / "source-atl24.parquet"
        # SlideRule's Arrow filename field is limited to 127 bytes, even on
        # systems supporting longer filesystem paths. Keep the wire path short.
        staging = tempfile.TemporaryDirectory(prefix="ba-")
        part = Path(staging.name) / "r.parquet"
        publication = folder / ("p-" + uuid.uuid4().hex[:12] + ".part")
        params = dict(parameters)
        params["output"] = dict(path=str(part), format="geoparquet", open_on_complete=False)
        try:
            if len(os.fsencode(str(part))) >= 128:
                raise ValueError("SlideRule temporary path exceeds 127 bytes. Choose a shorter Windows TEMP directory.")
            self.log("Requesting SlideRule ATL24; pause/cancel is checked when the request finishes.")
            result = sr.run("atl24x", params, session=session_obj)
            if self.cancelled():
                raise InterruptedError("ATL24 request cancelled before publication")
            if not part.is_file():
                if isinstance(result, str) and result != str(part) and any(k in result.lower() for k in ("error", "failed", "timeout", "http")):
                    raise ValueError(result)
                json_atomic(
                    folder / "empty-result.json",
                    dict(
                        status="verified_empty_after_read",
                        source_path=None,
                        received_count=0,
                        reason="no_granules_or_points_in_window",
                        t0=params.get("t0"),
                        t1=params.get("t1"),
                    ),
                )
                self.log("No ATL24 data found in this time window; continuing with remaining dates.")
                return None
            import pyarrow.parquet as pq
            # Own the file handle so a failed Arrow constructor cannot retain a
            # Windows lock while its exception traceback is being handled.
            with part.open('rb') as stream:
                with pq.ParquetFile(stream) as parquet:
                    count = parquet.metadata.num_rows
            shutil.copyfile(part, publication)
            if self.cancelled():
                raise InterruptedError("ATL24 request cancelled before publication")
            os.replace(publication, target)
            self.log(f"Received and verified ATL24 GeoParquet: {count:,} rows.")
            return target
        except InterruptedError:
            raise
        except Exception as exc:
            kind = classify_sliderule_error(exc)
            if kind == "auth_expired":
                auth_mgr.invalidate_session(clear_persistent=False)
                raise ValueError("Your SlideRule session has expired. Please sign in with GitHub again.") from None
            if kind == "auth_rejected":
                raise ValueError("SlideRule Earth rejected authorization (HTTP 403). Verify GitHub authorization.") from None
            raise ValueError("SlideRule ATL24 error: " + sanitize_sliderule_text(exc)) from None
        finally:
            publication.unlink(missing_ok=True)
            staging.cleanup()

    def close(self):
        # Authentication belongs to the shared manager; do not log it out here.
        self._client = None


def download(area, start, end, output_folder, *, threshold, log=lambda m: None, cancelled=lambda: False, request_end_utc=None):
    """Download SlideRule ATL24 GeoParquet using shared Bathymetrix-AI GitHub session."""
    parms = {
        "poly": _service_polygon(area.wgs84),
        "t0": f"{start}T00:00:00Z",
        "t1": request_end_utc or f"{end}T23:59:59Z",
        "atl24": {"confidence_threshold": float(threshold),
                  "class_ph": ["bathymetry", "sea_surface", "unclassified"]},
    }
    client = ATL24Transport(log=log, cancelled=cancelled)
    try:
        path = client.request(parms, output_folder)
        return save_points(path, area, start, end, float(threshold), parms,
                           Path(output_folder), log, cancelled=cancelled)
    finally:
        client.close()


def import_parquet(source_path, area, start, end, threshold, output_folder, log=lambda m: None, cancelled=lambda: False):
    src = Path(source_path).resolve()
    if not src.is_file():
        raise ValueError("ATL24 Parquet file not found")
    out_dir = Path(output_folder)
    out_dir.mkdir(parents=True, exist_ok=True)
    request_meta = {
        "source_parquet": str(src),
        "confidence_threshold": float(threshold),
        "endpoint": "atl24x",
    }
    return save_points(src, area, start, end, float(threshold), request_meta, out_dir, log, cancelled=cancelled)


def save_points(path, area, start, end, threshold, request, output, log, cancelled=lambda: False):
    # Native CRS/GeoPandas decoding must never run in QGIS's Qt worker process.
    from .atl_process import save_points_isolated
    return save_points_isolated(path, area, start, end, threshold, request, output, log, cancelled)
