"""Isolate native preview rendering from the running QGIS process.

Only display previews run here. Scientific processing and original data are
unchanged. A renderer/DLL failure becomes an ordinary worker error in QGIS.
"""
import importlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace


def _worker_environment(source):
    from .worker_security import worker_environment
    return worker_environment(source)


def _worker_command(request_path):
    from ...infrastructure.dependency_manager import _resolve_qgis_python_executable
    from .worker_security import worker_command
    return worker_command(_resolve_qgis_python_executable(), __file__, request_path)


def render_preview(kind, record, area, viewport, size, log=lambda message: None,
                   cancelled=lambda: False, *, scl_mask=False, local_sources=None):
    if cancelled():
        raise InterruptedError("Preview cancelled")
    request = dict(kind=kind, record=record, area=dict(wgs84=area.wgs84),
                   viewport=list(viewport), size=list(size), scl_mask=bool(scl_mask),
                   local_sources=local_sources)
    with tempfile.TemporaryDirectory(prefix="bathy-preview-") as folder:
        root = Path(folder)
        request_path = root / "request.json"
        request_path.write_text(json.dumps(request, allow_nan=False), encoding="utf-8")
        events_path = root / "events.jsonl"
        events_path.touch()
        process = None
        with (root / "worker.log").open("w", encoding="utf-8") as worker_log, events_path.open(encoding="utf-8") as events:
            try:
                environment = os.environ.copy()
                environment["PYTHONDONTWRITEBYTECODE"] = "1"
                environment["MPLBACKEND"] = "Agg"
                for _k, _v in (("OMP_NUM_THREADS", "1"), ("OPENBLAS_NUM_THREADS", "1"), ("GDAL_CACHEMAX", "64")):
                    environment.setdefault(_k, _v)
                process = subprocess.Popen(  # nosec B603
                    _worker_command(request_path), stdin=subprocess.DEVNULL,
                    stdout=worker_log, stderr=subprocess.STDOUT, env=_worker_environment(environment), cwd=str(Path(__file__).resolve().parents[2]),
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                started = time.monotonic()
                pending = ""
                while True:
                    if cancelled():
                        raise InterruptedError("Preview cancelled")
                    pending += events.read()
                    lines = pending.split("\n")
                    pending = lines.pop()
                    for line in lines:
                        if not line:
                            continue
                        event = json.loads(line)
                        if "message" in event:
                            log(event["message"])
                        elif "progress" in event and hasattr(log, "progress"):
                            log.progress(event["progress"])
                    if process.poll() is not None:
                        break
                    if time.monotonic() - started > 300:
                        raise TimeoutError("Preview timed out; QGIS session is retained. Retry the scene.")
                    time.sleep(0.05)
                if process.returncode:
                    raise RuntimeError(
                        "Preview renderer stopped (exit 0x%08X). QGIS session is retained. "
                        "Retry the scene or use downloaded local imagery." % (process.returncode & 0xffffffff)
                    )
                result_path = root / "result.json"
                if not result_path.is_file():
                    raise RuntimeError("Preview renderer returned no result; retry the scene.")
                result = json.loads(result_path.read_text(encoding="utf-8"))
                if "error" in result:
                    raise RuntimeError(result["error"])
                if not result.get("empty"):
                    result["rgba"] = (root / "rgba.bin").read_bytes()
                    if len(result["rgba"]) != result["width"] * result["height"] * 4:
                        raise ValueError("Preview renderer returned an incomplete image")
                return result
            finally:
                if process is not None and process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=5)


def render_scene(item, area, viewport, size, log=lambda message: None,
                 cancelled=lambda: False, scl_mask=False, local_sources=None):
    return render_preview("scene", item, area, viewport, size, log, cancelled,
                          scl_mask=scl_mask, local_sources=local_sources)


def render_median(record, area, viewport, size, log=lambda message: None, cancelled=lambda: False):
    return render_preview("median", record, area, viewport, size, log, cancelled)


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


def render_depth(path, area, log=lambda message: None, cancelled=lambda: False):
    return render_preview("depth", str(path), area, [], [0, 0], log, cancelled)


def _worker_main(request_path):
    _configure_proj_env()
    # This process deliberately does not initialize QGIS or import Qt.
    # Initialize DLL search paths before loading rasterio/pyproj on Windows.
    dll_handles = []
    if os.name == "nt":
        for entry in os.environ.get("PATH", "").split(os.pathsep):
            if entry and Path(entry).is_dir():
                try:
                    dll_handles.append(os.add_dll_directory(entry))
                except OSError:
                    pass
    plugin = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(plugin.parent))
    root = Path(request_path).parent

    class Reporter:
        def __init__(self, stream): self.stream = stream
        def event(self, value):
            self.stream.write(json.dumps(value) + "\n")
            self.stream.flush()
        def __call__(self, message): self.event(dict(message=str(message)))
        def progress(self, value): self.event(dict(progress=value))

    with (root / "events.jsonl").open("a", encoding="utf-8") as stream:
        log = Reporter(stream)
        try:
            request = json.loads(Path(request_path).read_text(encoding="utf-8"))
            area = SimpleNamespace(**request["area"])
            if request["kind"] == "scene":
                renderer = importlib.import_module(plugin.name + ".core.studio_adapters.scene_preview")
                result = renderer.render_scene(
                    request["record"], area, request["viewport"], request["size"], log,
                    scl_mask=request["scl_mask"], local_sources=request["local_sources"],
                )
            elif request["kind"] == "median":
                renderer = importlib.import_module(plugin.name + ".qgis_interface.studio.median_display")
                result = renderer.render_median(request["record"], area, request["viewport"], request["size"], log)
            elif request["kind"] == "depth":
                try:
                    pyproj_datadir = importlib.import_module("pyproj.datadir")
                    proj_dir = os.environ.get("PROJ_DATA") or pyproj_datadir.get_data_dir()
                    if proj_dir:
                        pyproj_datadir.set_data_dir(proj_dir)
                except Exception:
                    pass
                renderer = importlib.import_module(plugin.name + ".qgis_interface.studio.depth_display")
                result = renderer.render_depth(request["record"], area)
            else:
                raise ValueError("Unsupported preview kind")
            rgba = result.pop("rgba", None)
            if rgba is not None:
                (root / "rgba.bin").write_bytes(rgba)
        except Exception as exc:
            result = dict(error=f"{type(exc).__name__}: {exc}")
        (root / "result.json").write_text(json.dumps(result, allow_nan=False), encoding="utf-8")


if __name__ == "__main__":
    _worker_main(sys.argv[1])
