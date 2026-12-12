"""Isolated worker subprocess for Step 5 OSW, water masking, and spectral preparation.

Runs Fiona/PROJ/GDAL/rasterio operations outside the host QGIS GUI process so
C++ PROJ contexts never collide with QGIS threads on Windows.
"""

from dataclasses import asdict, is_dataclass
import importlib
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
import threading
import traceback


def _plugin_root():
    return Path(__file__).resolve().parents[2]


def _serialize_area(area):
    if area is None:
        return None
    if is_dataclass(area):
        return asdict(area)
    if isinstance(area, dict):
        return dict(area)
    return {
        "wgs84": area.wgs84,
        "utm": area.utm,
        "epsg": int(area.epsg),
        "warnings": list(getattr(area, "warnings", []) or []),
    }


def _worker_env():
    env = os.environ.copy()
    plugin_dir = _plugin_root()
    extra_paths = [str(plugin_dir.parent), str(plugin_dir)]
    existing = [p for p in env.get("PYTHONPATH", "").split(os.pathsep) if p]
    env["PYTHONPATH"] = os.pathsep.join(dict.fromkeys(extra_paths + existing))
    env["PYTHONIOENCODING"] = "utf-8"
    env.setdefault("OMP_NUM_THREADS", "1")
    env.setdefault("OPENBLAS_NUM_THREADS", "1")
    env.setdefault("MKL_NUM_THREADS", "1")
    env.setdefault("NUMEXPR_NUM_THREADS", "1")
    env.setdefault("GDAL_NUM_THREADS", "1")
    env.setdefault("GDAL_CACHEMAX", "64")
    return env


def _worker_environment(source):
    from .worker_security import worker_environment
    return worker_environment(source)


def _worker_command(request_path):
    from ...infrastructure.dependency_manager import _resolve_qgis_python_executable
    from .worker_security import worker_command
    return worker_command(_resolve_qgis_python_executable(), __file__, request_path)


def _configure_proj_env():
    candidates = [
        os.environ.get("PROJ_DATA", ""),
        os.environ.get("PROJ_LIB", ""),
        str(Path(sys.executable).resolve().parent.parent / "share" / "proj"),
        str(Path(sys.executable).resolve().parent / "share" / "proj"),
        str(Path(sys.prefix) / "share" / "proj"),
    ]
    for candidate in candidates:
        if candidate and (Path(candidate) / "proj.db").is_file():
            os.environ["PROJ_DATA"] = candidate
            os.environ["PROJ_LIB"] = candidate
            break
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    os.environ.setdefault("MKL_NUM_THREADS", "1")
    os.environ.setdefault("NUMEXPR_NUM_THREADS", "1")
    os.environ.setdefault("GDAL_NUM_THREADS", "1")
    os.environ.setdefault("GDAL_CACHEMAX", "64")


def _worker_error(message, exc_type="RuntimeError"):
    print(json.dumps({"type": "error", "error_type": exc_type, "message": str(message)}), flush=True)


class _WorkerLog:
    def __call__(self, message):
        print(json.dumps({"type": "log", "message": str(message)}), flush=True)

    def progress(self, data):
        print(json.dumps({"type": "progress", "data": data}), flush=True)


def run_isolated(action, payload, log=lambda m: None, cancelled=lambda: False):
    if cancelled():
        raise InterruptedError(f"{action} cancelled")

    data = dict(payload)
    if "area" in data:
        data["area"] = _serialize_area(data["area"])

    with tempfile.TemporaryDirectory(prefix="bmx_mask_") as tmp_dir:
        tmp = Path(tmp_dir)
        req_path = tmp / "request.json"
        res_path = tmp / "response.json"
        cancel_path = tmp / "cancel.flag"
        req_path.write_text(
            json.dumps(
                {
                    "action": action,
                    "payload": data,
                    "response_path": str(res_path),
                    "cancel_path": str(cancel_path),
                }
            ),
            encoding="utf-8",
        )

        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        proc = subprocess.Popen(  # nosec B603
            _worker_command(req_path),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=_worker_environment(_worker_env()),
            cwd=str(_plugin_root()),
            creationflags=creationflags,
        )

        events = queue.Queue()

        def _drain_stdout():
            try:
                if not (proc.stdout is not None):
                    raise RuntimeError('Invalid runtime stream or localization catalog')
                for line in proc.stdout:
                    events.put(("stdout", line))
            finally:
                events.put(("stdout_eof", None))

        def _drain_stderr():
            chunks = []
            try:
                if not (proc.stderr is not None):
                    raise RuntimeError('Invalid runtime stream or localization catalog')
                chunks = proc.stderr.read()
            finally:
                events.put(("stderr", chunks))

        t_out = threading.Thread(target=_drain_stdout, daemon=True)
        t_err = threading.Thread(target=_drain_stderr, daemon=True)
        t_out.start()
        t_err.start()

        stderr_text = ""
        worker_error = None
        stdout_done = False
        stderr_done = False

        def _handle_line(raw):
            nonlocal worker_error
            line = (raw or "").strip()
            if not line:
                return
            try:
                evt = json.loads(line)
            except ValueError:
                log(line)
                return
            kind = evt.get("type")
            if kind == "log":
                log(evt.get("message", ""))
            elif kind == "progress":
                cb = getattr(log, "progress", None)
                if cb:
                    cb(evt.get("data"))
            elif kind == "error":
                worker_error = evt

        try:
            while not (stdout_done and stderr_done and proc.poll() is not None):
                if cancelled():
                    try:
                        cancel_path.write_text("1", encoding="utf-8")
                    except OSError:
                        pass
                    try:
                        proc.wait(timeout=1.5)
                    except subprocess.TimeoutExpired:
                        proc.terminate()
                        try:
                            proc.wait(timeout=2.0)
                        except subprocess.TimeoutExpired:
                            proc.kill()
                    raise InterruptedError(f"{action} cancelled")
                try:
                    kind, value = events.get(timeout=0.1)
                except queue.Empty:
                    continue
                if kind == "stdout":
                    _handle_line(value)
                elif kind == "stdout_eof":
                    stdout_done = True
                elif kind == "stderr":
                    stderr_text = value or ""
                    stderr_done = True

            while not events.empty():
                kind, value = events.get_nowait()
                if kind == "stdout":
                    _handle_line(value)
                elif kind == "stderr" and value:
                    stderr_text = value

            returncode = proc.wait()
        except Exception:
            if proc.poll() is None:
                try:
                    proc.terminate()
                except OSError:
                    pass
            raise

        if worker_error is not None:
            etype = worker_error.get("error_type", "RuntimeError")
            msg = worker_error.get("message", "Worker failed")
            if etype == "InterruptedError":
                raise InterruptedError(msg)
            if etype == "ValueError":
                raise ValueError(msg)
            raise RuntimeError(msg)

        if returncode != 0 or not res_path.is_file():
            detail = (stderr_text or "").strip()
            raise RuntimeError(detail or f"{action} worker exited with code {returncode}")

        return json.loads(res_path.read_text(encoding="utf-8"))


def _worker_main(request_path):
    _configure_proj_env()
    req = json.loads(Path(request_path).read_text(encoding="utf-8"))
    action = req["action"]
    payload = req["payload"]
    res_path = Path(req["response_path"])
    cancel_path = Path(req["cancel_path"])

    plugin_dir = _plugin_root()
    parent_str = str(plugin_dir.parent)
    if parent_str not in sys.path:
        sys.path.insert(0, parent_str)
    pkg = plugin_dir.name

    try:
        pyproj_datadir = importlib.import_module("pyproj.datadir")
        proj_dir = os.environ.get("PROJ_DATA") or pyproj_datadir.get_data_dir()
        if proj_dir:
            pyproj_datadir.set_data_dir(proj_dir)
    except Exception:
        pass

    geo_mod = importlib.import_module(f"{pkg}.core.studio_adapters.geo")
    Area = geo_mod.Area
    area_raw = payload.get("area")
    area_obj = Area(**area_raw) if isinstance(area_raw, dict) else None
    wlog = _WorkerLog()

    def _cancelled():
        return cancel_path.exists()

    try:
        if action == "osw_generate":
            osw_bridge = importlib.import_module(f"{pkg}.qgis_interface.studio.osw_bridge")
            result = osw_bridge.generate(
                payload["records"],
                payload["items"],
                area_obj,
                payload["root"],
                payload["output"],
                payload.get("method"),
                log=wlog,
                cancelled=_cancelled,
                import_path=payload.get("import_path"),
                deep_reference=payload.get("deep_reference"),
                spectral_output=payload.get("spectral_output"),
            )
        elif action == "osw_accept":
            osw_bridge = importlib.import_module(f"{pkg}.qgis_interface.studio.osw_bridge")
            result = osw_bridge.accept_checked(
                payload["state"],
                payload["candidate_id"],
                payload["records"],
                area_obj,
                _cancelled,
            )
        elif action == "complete_spectral":
            spectral_mod = importlib.import_module(f"{pkg}.core.studio_adapters.spectral_medians")
            result = spectral_mod.complete_months(
                payload["records"],
                payload["items"],
                area_obj,
                payload["root"],
                payload["output"],
                log=wlog,
                cancelled=_cancelled,
            )
        elif action == "water_generate":
            spectral_mod = importlib.import_module(f"{pkg}.core.studio_adapters.spectral_medians")
            water_mod = importlib.import_module(f"{pkg}.core.studio_adapters.watermask")
            completed = spectral_mod.complete_months(
                payload["records"],
                payload["items"],
                area_obj,
                payload["root"],
                payload["spectral_output"],
                log=wlog,
                cancelled=_cancelled,
            )
            result = water_mod.generate(
                completed,
                area_obj,
                payload["output"],
                payload["method"],
                payload.get("threshold", 0.0),
                wlog,
                _cancelled,
            )
            result["records"] = completed
        elif action == "identify_inspect":
            identify_mod = importlib.import_module(f"{pkg}.core.studio_adapters.identify")
            result = identify_mod.inspect(payload["context"], _cancelled)
        elif action == "control_describe":
            cp_mod = importlib.import_module(f"{pkg}.core.studio_adapters.control_points")
            p = payload["path"]
            meta = cp_mod.describe(p)
            result = {
                "path": str(Path(p).resolve()),
                "identity": cp_mod.file_identity(p),
                "format": meta["format"],
                "fields": meta["fields"],
                "source_crs": meta["crs"],
                "samples": meta.get("samples", {}),
            }
        elif action == "control_review":
            sc_mod = importlib.import_module(f"{pkg}.core.studio_adapters.spatial_correction")
            cp_mod = importlib.import_module(f"{pkg}.core.studio_adapters.control_points")
            snapshot = sc_mod.baseline(payload["project"], payload["source"], payload["stage3_run"])
            audit = cp_mod.review(
                payload["source"],
                payload["spec"],
                _cancelled,
                lambda e: wlog.progress({"percent": e.get("percent"), "label": {"tidal_download": "Downloading verified NASA GOT4.10c", "tidal_prepare": "Preparing tide model cache"}.get(e.get("phase"), e.get("phase", ""))}),
            )
            result = {"snapshot": snapshot, "audit": audit}
        else:
            raise ValueError(f"Unknown mask worker action: {action}")
    except InterruptedError as exc:
        _worker_error(str(exc), "InterruptedError")
        return 2
    except ValueError as exc:
        _worker_error(str(exc), "ValueError")
        return 1
    except Exception as exc:
        _worker_error(f"{type(exc).__name__}: {exc}\n{traceback.format_exc()}", type(exc).__name__)
        return 1

    res_path.write_text(json.dumps(result, default=str), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(_worker_main(sys.argv[1]))
