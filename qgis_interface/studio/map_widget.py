# -*- coding: utf-8 -*-
"""
Language-aware OSM vector basemap (MapLibre / QtWebEngine) with structured
WebGL/renderer/network diagnostics and automatic or manual fallback to an
interactive native QGIS QgsMapCanvas + OpenStreetMap raster backend.
"""
from ...core.studio_adapters.runtime_paths import project_path

import base64
import json
import math
import os
from pathlib import Path
from typing import Optional

from pyproj import Transformer

from .canvas_map_backend import _QGIS_CANVAS_AVAILABLE, QgsMapCanvasOsmBackend
from .qt_compat import (
    QBuffer,
    QFrame,
    QHBoxLayout,
    QImage,
    QIODevice,
    QLabel,
    QObject,
    QPushButton,
    QStackedWidget,
    Qt,
    QTimer,
    QUrl,
    QVBoxLayout,
    QWidget,
    Signal,
    Slot,
)


def world(lon, lat, z):
    size = 256 * (2 ** z)
    lat = max(-85.0511, min(85.0511, lat))
    return (
        (lon + 180.0) / 360.0 * size,
        (1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0 * size,
    )


def geographic(x, y, z):
    size = 256 * (2 ** z)
    return x / size * 360.0 - 180.0, math.degrees(math.atan(math.sinh(math.pi * (1.0 - 2.0 * y / size))))


def classify_error_message(message: str, default_kind: str = "style_failed"):
    msg = str(message or "Unknown basemap error")
    low = msg.lower()
    if any(tok in low for tok in ("webgl", "opengl", "bindtocurrentsequence", "gl_vendor", "gl_renderer", "context")):
        return "webgl_failed", msg
    if any(tok in low for tok in ("render process", "crashed", "terminated")):
        return "renderer_terminated", msg
    if any(tok in low for tok in ("fetch", "network", "internet", "timeout", "err_")):
        return "network_failed", msg
    return default_kind, msg


class Bridge(QObject):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner

    @Slot()
    def ready(self):
        self.owner.loaded = True
        self.owner._on_maplibre_ready()

    @Slot(str)
    def camera(self, payload):
        lon, lat, zoom = json.loads(payload)
        self.owner.zoom = zoom
        self.owner.center = world(lon, lat, zoom)
        self.owner.viewChanged.emit()

    @Slot(str)
    def polygon(self, payload):
        self.owner.polygonDrawn.emit(json.loads(payload))

    @Slot(str)
    def deepReference(self, payload):
        self.owner.deepReferenceDrawn.emit(json.loads(payload))

    @Slot(str)
    def profile(self, payload):
        self.owner.profileDrawn.emit(json.loads(payload))

    @Slot(str)
    def identify(self, payload):
        self.owner.identifyRequested.emit(json.loads(payload))

    @Slot(str)
    def toolMode(self, mode):
        self.owner.toolChanged.emit(mode)

    @Slot(str)
    def error(self, message):
        kind, clean_msg = classify_error_message(message)
        self.owner._handle_web_error(kind, clean_msg)

    @Slot(str)
    def errorPayload(self, payload):
        try:
            data = json.loads(payload)
            kind = str(data.get("kind") or "style_failed")
            msg = str(data.get("message") or "Basemap error")
        except Exception:
            kind, msg = classify_error_message(payload)
        self.owner._handle_web_error(kind, msg)


class MapWidget(QWidget):
    profileDrawn = Signal(dict)
    identifyRequested = Signal(dict)
    toolChanged = Signal(str)
    polygonDrawn = Signal(dict)
    deepReferenceDrawn = Signal(dict)
    notice = Signal(str)
    viewChanged = Signal()
    layersChanged = Signal()
    backendChanged = Signal(str)

    def __init__(self, cache):
        super().__init__()
        from .qt_compat import QSizePolicy
        self._cache = Path(cache)
        self.setMinimumSize(180, 0)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        self._resize_timer = QTimer(self)
        self._resize_timer.setSingleShot(True)
        self._resize_timer.timeout.connect(lambda: self._call("resize"))

        # Shared persistent map state across backends
        self.zoom = 5
        self.center = world(33, 26, 5)
        self.roi = []
        self.geometry = None
        self.points = []
        self.overlay = None
        self.osw_geometry = None
        self.deep_reference_geometry = None
        self.water_geometry = None
        self.domain_geometry = None
        self.noaa_features = []
        self.noaa_month = None
        self.control_features = []
        self.validation_features = []
        self.profile_geometry = None
        self.profile_band = None
        self._identify_location = None

        self.layers = {
            "basemap": {
                "label": "OpenStreetMap",
                "kind": "basemap",
                "visible": True,
                "legend": {"description": "OSM basemap"},
            }
        }
        self.raster_layers = {}
        self.active_raster = None
        self.layer_order = ["basemap"]
        self._identify = False
        self.language = "en"
        self.loaded = False
        self.map_error = None
        self.last_error_kind: Optional[str] = None
        self.last_error_message: Optional[str] = None
        self._reported_error_kinds = set()
        self.active_backend = "unavailable"
        self.web = None
        self.canvas_backend: Optional[QgsMapCanvasOsmBackend] = None
        self._points_features = []
        self._point_meta = {}
        self._interface_labels = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)

        # Diagnostic & Backend Control Banner (shown on fallback / error / user switch)
        self.diag_bar = QFrame(self)
        self.diag_bar.setObjectName("BathymetrixMapDiagnosticBar")
        self.diag_bar.setStyleSheet(
            "#BathymetrixMapDiagnosticBar {background:#fff8e6;border:1px solid #f0c36d;border-radius:4px}"
            " QLabel {color:#5c3d04;font-size:11px}"
        )
        dlay = QHBoxLayout(self.diag_bar)
        dlay.setContentsMargins(6, 3, 6, 3)
        dlay.setSpacing(6)
        self.diag_label = QLabel("")
        self.diag_label.setWordWrap(True)
        dlay.addWidget(self.diag_label, 1)
        self.retry_webgl_button = QPushButton("Retry WebGL")
        self.retry_webgl_button.clicked.connect(self.retry_webgl)
        dlay.addWidget(self.retry_webgl_button)
        self.switch_backend_button = QPushButton("Use Native QGIS OSM")
        self.switch_backend_button.clicked.connect(self._toggle_backend_clicked)
        dlay.addWidget(self.switch_backend_button)
        self.diag_dismiss_button = QPushButton("×")
        self.diag_dismiss_button.setFixedWidth(26)
        self.diag_dismiss_button.setToolTip("Dismiss notice (backend remains active)")
        self.diag_dismiss_button.clicked.connect(self.diag_bar.hide)
        dlay.addWidget(self.diag_dismiss_button)
        self.diag_bar.hide()
        layout.addWidget(self.diag_bar)

        self.stack = QStackedWidget(self)
        layout.addWidget(self.stack, 1)
        self._fallback_placeholder = QLabel("OSM · geometry/unit-test mode")
        self._fallback_placeholder.setAlignment(Qt.AlignCenter)
        self.stack.addWidget(self._fallback_placeholder)

        self.headless = os.environ.get("QT_QPA_PLATFORM") == "offscreen" and os.environ.get("BATHYMETRIX_LIVE_MAP_TEST") != "1"
        if self.headless:
            if self._can_use_canvas_backend():
                self.active_backend = "unavailable"
            return

        # Native vector tiles support language changes without the QGIS 4
        # Qt Quick/WebEngine graphics dependency. Keep WebGL as an explicit option.
        if self._can_use_canvas_backend():
            self.switch_backend('qgs_canvas_osm')
            self._update_diag_banner('Loading multilingual OpenStreetMap vector tiles…',can_retry=False)
            return
        self._init_webengine()
        if self.web is None:
            self._handle_web_error(
                "missing_webengine",
                "QtWebEngineView is unavailable; using native QGIS OSM canvas.",
            )

    def _can_use_canvas_backend(self) -> bool:
        if not _QGIS_CANVAS_AVAILABLE:
            return False
        try:
            from qgis.core import QgsApplication
            return QgsApplication.instance() is not None
        except Exception:
            return False

    def _ensure_canvas_backend(self) -> Optional[QgsMapCanvasOsmBackend]:
        if self.canvas_backend is not None:
            return self.canvas_backend
        if not self._can_use_canvas_backend():
            return None
        try:
            self.canvas_backend = QgsMapCanvasOsmBackend(self)
            self.stack.addWidget(self.canvas_backend)
            return self.canvas_backend
        except Exception as exc:
            self._emit_notice_once("canvas_init_failed", f"Native QGIS OSM canvas failed: {exc}")
            return None

    def _init_webengine(self) -> None:
        from .qt_compat import (
            QWebChannel,
            QWebEnginePage,
            QWebEngineProfile,
            QWebEngineSettings,
            QWebEngineView,
        )

        if QWebEngineView is None:
            self.web = None
            return

        if self.web is not None:
            try:
                self.stack.removeWidget(self.web)
                self.web.deleteLater()
            except Exception:
                pass
            self.web = None

        self.loaded = False
        self.web = QWebEngineView(self)
        self.profile = QWebEngineProfile("BathymetrixStudioOSM", self)
        cache_dir = self._cache / "osm-vector"
        cache_dir.mkdir(parents=True, exist_ok=True)
        self.profile.setCachePath(str(cache_dir / "http"))
        self.profile.setPersistentStoragePath(str(cache_dir / "storage"))
        self.profile.setHttpUserAgent("Bathymetrix-AI-Studio/9.0 (QGIS desktop; interactive OSM)")
        page = QWebEnginePage(self.profile, self.web)
        self.web.setPage(page)
        page.renderProcessTerminated.connect(self._on_render_process_terminated)

        settings = self.web.settings()
        settings.setAttribute(QWebEngineSettings.JavascriptEnabled, True)
        settings.setAttribute(QWebEngineSettings.LocalContentCanAccessFileUrls, True)
        settings.setAttribute(QWebEngineSettings.LocalContentCanAccessRemoteUrls, True)

        self.channel = QWebChannel(page)
        self.bridge = Bridge(self)
        self.channel.registerObject("bridge", self.bridge)
        page.setWebChannel(self.channel)

        self.stack.addWidget(self.web)
        self.stack.setCurrentWidget(self.web)
        self.active_backend = "maplibre"
        self.backendChanged.emit("maplibre")
        self.web.setUrl(QUrl.fromLocalFile(str(Path(__file__).parent / "resources" / "map.html")))

    def _on_maplibre_ready(self) -> None:
        if self.active_backend == "maplibre":
            self.last_error_kind = None
            self.last_error_message = None
            self.diag_bar.hide()
            self._apply_state()
            self.backendChanged.emit("maplibre")

    def _on_render_process_terminated(self, status, exit_code: int) -> None:
        self.loaded = False
        self._handle_web_error(
            "renderer_terminated",
            f"Embedded WebEngine renderer terminated (status={status}, code={exit_code}).",
        )

    def _emit_notice_once(self, dedup_key: str, text: str) -> None:
        if dedup_key not in self._reported_error_kinds:
            self._reported_error_kinds.add(dedup_key)
            self.notice.emit(text)

    def _handle_web_error(self, kind: str, message: str) -> None:
        self.last_error_kind = kind
        self.last_error_message = message
        self.map_error = message
        self._emit_notice_once(kind, f"Basemap [{kind}]: {message}")

        # Auto-fallback seamlessly when renderer crashes, WebGL fails, or WebEngine is missing
        if kind in ("missing_webengine", "renderer_terminated", "webgl_failed"):
            if self.switch_backend("qgs_canvas_osm"):
                mode = 'multilingual native vector map' if getattr(self.canvas_backend,'vector_ready',False) else 'native map (vector tiles are loading)'
                self._update_diag_banner(
                    f"WebGL unavailable ({kind}). Using the {mode}.",
                    can_retry=True,
                )
                return
        self._update_diag_banner(message, can_retry=True)

    def _update_diag_banner(self, text: str, can_retry: bool = True) -> None:
        self.diag_label.setText(text)
        if self.active_backend == "qgs_canvas_osm":
            self.retry_webgl_button.setVisible(bool(can_retry and not self.headless))
            self.switch_backend_button.setVisible(False)
        else:
            self.retry_webgl_button.setVisible(False)
            self.switch_backend_button.setText("Use Native QGIS OSM")
            self.switch_backend_button.setVisible(self._can_use_canvas_backend())
        self.diag_bar.show()

    def _toggle_backend_clicked(self) -> None:
        if self.active_backend == "qgs_canvas_osm":
            self.retry_webgl()
        else:
            self.switch_backend("qgs_canvas_osm")

    def retry_webgl(self) -> bool:
        """Re-attempt MapLibre/WebGL initialization without discarding any project/map state."""
        self._reported_error_kinds.discard("renderer_terminated")
        self._reported_error_kinds.discard("webgl_failed")
        self._reported_error_kinds.discard("style_failed")
        self.map_error = None
        if self.headless:
            return False
        self._init_webengine()
        return self.web is not None

    def switch_backend(self, target: str) -> bool:
        """Switch explicitly between 'maplibre' and 'qgs_canvas_osm', preserving shared state."""
        if target == "qgs_canvas_osm":
            backend = self._ensure_canvas_backend()
            if backend is None:
                return False
            self.stack.setCurrentWidget(backend)
            self.active_backend = "qgs_canvas_osm"
            backend.sync_all_from_owner()
            if not self.last_error_kind:
                self._update_diag_banner(
                    "Native QGIS basemap; multilingual vector tiles are loading.",
                    can_retry=False,
                )
            self.backendChanged.emit("qgs_canvas_osm")
            return True

        if target == "maplibre":
            if self.web is None:
                self._init_webengine()
            if self.web is None:
                return False
            self.stack.setCurrentWidget(self.web)
            self.active_backend = "maplibre"
            if self.loaded:
                self._apply_state()
                self.diag_bar.hide()
            self.backendChanged.emit("maplibre")
            return True

        return False

    def _call(self, method, *args):
        if self.active_backend == "qgs_canvas_osm" and self.canvas_backend is not None:
            b = self.canvas_backend
            if method == "setLanguage":
                b.set_language(args[0])
            elif method == "setIdentify":
                b.set_identify(args[0])
            elif method == "setIdentifyLocation":
                self._identify_location = args[0] if args else None
                b.set_identify_location(self._identify_location)
            elif method == "setView":
                b.set_view(*args)
            elif method == "setRoi":
                b.set_roi(args[0])
            elif method == "resetArea":
                b.set_roi(None)
                b.clear_raster_layers()
                b.set_deep_reference(None)
                b.set_points([], {})
            elif method == "beginDraw":
                b.begin_draw(args[0] if args else "study")
            elif method == "beginDeepReferenceDraw":
                b.begin_draw("deep_reference")
            elif method == "cancelDrawing":
                b.cancel_drawing()
            elif method == "setOsw":
                b.set_osw(args[0])
            elif method == "setDeepReference":
                b.set_deep_reference(args[0])
            elif method == "setWater":
                b.set_water(args[0])
            elif method == "setNoaa":
                b.set_noaa(args[0])
            elif method == "setControls":
                b.set_controls(args[0])
            elif method == "setValidation":
                self.validation_features = args[0] if args else []
                b.set_validation(self.validation_features)
            elif method == "setProfile":
                self.profile_geometry = args[0] if len(args) > 0 else None
                self.profile_band = args[1] if len(args) > 1 else None
                b.set_profile(self.profile_geometry, self.profile_band)
            elif method == "setPoints":
                b.set_points(args[0], args[1] if len(args) > 1 else {})
            elif method == "setLayerVisibility":
                b.set_layer_visibility(*args)
            elif method == "setLayerOrder":
                b.apply_layer_order(args[0])
            elif method == "removeRasterLayer":
                b.remove_raster_layer(args[0])
            elif method == "clearRasterLayers":
                b.clear_raster_layers()
            elif method == "clearOverlay":
                pass
            elif method == "setPolygonStyle":
                b.set_polygon_style(*args)
            elif method == "setInterfaceLabels":
                self._interface_labels = dict(args[0] or {}) if args else {}
            return

        if method == "setValidation" and args:
            self.validation_features = args[0]
        elif method == "setProfile":
            self.profile_geometry = args[0] if len(args) > 0 else None
            self.profile_band = args[1] if len(args) > 1 else None
        elif method == "setIdentifyLocation":
            self._identify_location = args[0] if args else None
        elif method == "setInterfaceLabels" and args:
            self._interface_labels = dict(args[0] or {})

        if self.web and self.loaded:
            self.web.page().runJavaScript(
                "bathymetrix." + method + "(" + ",".join(json.dumps(a) for a in args) + ");"
            )

    def set_identify(self, enabled):
        self._identify = bool(enabled)
        self._call("setIdentify", self._identify)
        self.toolChanged.emit("identify" if enabled else "pan")

    def set_language(self, code):
        self.language = code if code in ("en", "ar", "fr", "sw", "ja", "zh", "it", "el") else "en"
        self._call("setLanguage", self.language)

    def _apply_state(self):
        from .display_style import FILL_OPACITY, OSW_COLOR, WATER_COLOR

        self._call("setPolygonStyle", FILL_OPACITY, WATER_COLOR, OSW_COLOR)
        self._call("setLanguage", self.language)
        self._call("setIdentify", self._identify)
        lon, lat = geographic(*self.center, self.zoom)
        self._call("setView", lon, lat, self.zoom)
        if self.geometry:
            self._call("setRoi", self.geometry)
        self._call("setPoints", self._points_features, self._point_meta)
        for key, (image, bounds, note) in list(self.raster_layers.items()):
            self._send_raster(key, image, bounds, note)
        self._call("setOsw", self.osw_geometry)
        self._call("setDeepReference", self.deep_reference_geometry)
        self._call("setWater", getattr(self, "water_geometry", None))
        self._call("setDomain", None)
        self._call("setNoaa", getattr(self, "noaa_features", []))
        self._call("setControls", getattr(self, "control_features", []))
        self._call("setValidation", getattr(self, "validation_features", []))
        if self.profile_geometry or self.profile_band:
            self._call("setProfile", self.profile_geometry, self.profile_band)
        for key, row in self.layers.items():
            self._call("setLayerVisibility", key, row["kind"], row["visible"])
        self.apply_layer_order()

    def viewport_mercator(self):
        circumference = 40075016.68557849
        scale = circumference / (256 * 2 ** self.zoom)
        return (
            (self.center[0] - self.width() / 2) * scale - circumference / 2,
            circumference / 2 - (self.center[1] + self.height() / 2) * scale,
            (self.center[0] + self.width() / 2) * scale - circumference / 2,
            circumference / 2 - (self.center[1] - self.height() / 2) * scale,
        )

    def reset_area(self):
        self.geometry = None
        self.roi = []
        self.set_deep_reference(None)
        self.clear_overlay()
        self.set_points([])
        self._call("resetArea")

    def draw_polygon(self):
        self._call("beginDraw")

    def draw_deep_reference(self):
        self._call("beginDeepReferenceDraw")

    def cancel_drawing(self):
        self._call("cancelDrawing")

    def set_deep_reference(self, geometry):
        if geometry is None:
            self.remove_layer("deep")
        else:
            self.register_layer(
                "deep",
                "Deep / Dark reference",
                "deep",
                geometry is not None,
                {"description": "Reference sample polygon", "color": "#d83ec2"},
            )
        self.deep_reference_geometry = geometry
        self._call("setDeepReference", geometry)
        self.apply_layer_order()

    def set_area(self, geometry):
        self.register_layer(
            "study",
            "Study area",
            "study",
            True,
            {"description": "Study boundary", "color": "#1375be"},
        )
        self.geometry = geometry
        rings = (
            geometry["coordinates"]
            if geometry["type"] == "Polygon"
            else [r for p in geometry["coordinates"] for r in p]
        )
        self.roi = [point for ring in rings for point in ring]
        self.clear_overlay()
        self._call("setRoi", geometry)
        self.fit(self.roi)
        self.apply_layer_order()

    def fit(self, coords):
        w = max(280, self.width() or 600)
        h = max(200, self.height() or 400)
        for z in range(18, 1, -1):
            xy = [world(*p, z) for p in coords]
            xs, ys = zip(*xy)
            if max(xs) - min(xs) < w * 0.75 and max(ys) - min(ys) < h * 0.75:
                break
        self.zoom = z
        self.center = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)
        lon, lat = geographic(*self.center, z)
        self._call("setView", lon, lat, z)
        self.viewChanged.emit()

    def set_overlay(self, image, bounds, note, layer_id=None, legend=None):
        import hashlib

        key = layer_id or "preview:" + hashlib.sha256(note.encode()).hexdigest()[:16]
        if self.active_raster and self.active_raster != key:
            self.set_layer_visibility(self.active_raster, False)
        self.overlay = (image, bounds, note)
        self.active_raster = key
        self.raster_layers[key] = (image, bounds, note)
        self.register_layer(key, note, "raster", True, legend or {"description": "RGB · Red / Green / Blue"})
        self._send_raster(key, image, bounds, note)

    def _send_raster(self, key, image, bounds, note):
        if self.active_backend == "qgs_canvas_osm" and self.canvas_backend is not None:
            self.canvas_backend.set_raster_layer(
                key, image, bounds, note, visible=self.layers[key]["visible"]
            )
            self.apply_layer_order()
            return
        if not self.loaded:
            return
        buffer = QBuffer()
        buffer.open(QIODevice.WriteOnly)
        image.save(buffer, "PNG")
        url = "data:image/png;base64," + base64.b64encode(bytes(buffer.data())).decode()
        inverse = Transformer.from_crs(3857, 4326, always_xy=True)
        west, north = inverse.transform(bounds[0], bounds[3])
        east, south = inverse.transform(bounds[2], bounds[1])
        self._call(
            "setRasterLayer",
            key,
            url,
            [[west, north], [east, north], [east, south], [west, south]],
            note,
            self.layers[key]["visible"],
        )
        self._call("setLayerVisibility", key, "raster", self.layers[key]["visible"])
        self.apply_layer_order()

    def apply_layer_order(self):
        self._call(
            "setLayerOrder",
            [dict(id=key, kind=self.layers[key]["kind"]) for key in self.layer_order if key in self.layers],
        )

    def reorder_layers(self, top_to_bottom):
        live = [key for key in top_to_bottom if key in self.layers]
        if set(live) != set(self.layers) or len(live) != len(self.layers):
            raise ValueError("Layer order must contain each existing layer once")
        self.layer_order = list(reversed(live))
        self.apply_layer_order()
        self.layersChanged.emit()

    def restore_layer_order(self, order):
        if not order:
            self.layer_order = [
                k
                for kind in ("basemap", "raster", "vector")
                for k in self.layer_order
                if k in self.layers
                and (
                    self.layers[k]["kind"] == kind
                    if kind != "vector"
                    else self.layers[k]["kind"] not in ("basemap", "raster")
                )
            ]
            self.apply_layer_order()
            self.layersChanged.emit()
            return
        self.layer_order = list(dict.fromkeys([*order, *self.layer_order]))
        self.apply_layer_order()
        self.layersChanged.emit()

    def set_raster_image(self, key, image, bounds, note):
        if key not in self.layers:
            return
        self.raster_layers[key] = (image, bounds, note)
        self._send_raster(key, image, bounds, note)
        self.apply_layer_order()

    def register_layer(self, key, label, kind, visible=True, legend=None):
        previous = self.layers.get(key, {})
        self.layers[key] = {
            **previous,
            "label": label,
            "kind": kind,
            "visible": False if previous.get("stale_after_reset") else visible,
            "legend": legend or previous.get("legend", {}),
        }
        if key not in self.layer_order:
            if kind == "raster":
                index = next(
                    (
                        i
                        for i, k in enumerate(self.layer_order)
                        if k in self.layers and self.layers[k]["kind"] not in ("basemap", "raster")
                    ),
                    len(self.layer_order),
                )
                self.layer_order.insert(index, key)
            else:
                live = [k for k in self.layer_order if k in self.layers and k != key]
                index = (
                    self.layer_order.index("points")
                    if live and live[-1] == "points" and key not in ("points", "controls")
                    else len(self.layer_order)
                )
                self.layer_order.insert(index, key)
        self.apply_layer_order()
        self.layersChanged.emit()

    def set_layer_visibility(self, key, visible):
        if key not in self.layers:
            return
        if visible and self.layers[key].get("stale_after_reset"):
            return
        self.layers[key]["visible"] = bool(visible)
        self._call("setLayerVisibility", key, self.layers[key]["kind"], bool(visible))
        self.layersChanged.emit()

    def set_water(self, geometry):
        self.water_geometry = geometry
        self._call("setWater", geometry)
        if geometry is None:
            self.remove_layer("water")
        else:
            self.register_layer(
                "water",
                "Water Mask polygon",
                "water",
                True,
                {"description": "Water extent · 25% fill opacity", "color": "#2878d0"},
            )
        self.apply_layer_order()

    def set_controls(self, features):
        self.control_features = features
        self._call("setControls", features)
        if features:
            self.register_layer(
                "controls",
                "Control points · " + str(len(features)),
                "controls",
                True,
                {"description": "Valid external control points;used for correction,not validation", "color": "#ed8b23"},
            )
        else:
            self.remove_layer("controls")
        self.apply_layer_order()

    def set_domain(self, geometry):
        self.domain_geometry = geometry
        self.layers.pop("domain", None)
        self._call("setDomain", None)
        self.layersChanged.emit()

    def remove_layer(self, key):
        row = self.layers.pop(key, None)
        self.raster_layers.pop(key, None)
        if self.active_raster == key:
            self.active_raster = None
            self.overlay = None
        if row:
            self._call("removeRasterLayer", key)
            self.apply_layer_order()
            self.layersChanged.emit()

    def set_noaa(self, features, month=None):
        self.noaa_features = features
        self.noaa_month = month
        self._call("setNoaa", features)
        values = [v["properties"]["kd_490"] for v in features]
        if not values:
            self.layers.pop("noaa", None)
            self.layersChanged.emit()
            return
        self.register_layer(
            "noaa",
            "NOAA Kd490 cells" + (" · " + str(month) if month else ""),
            "noaa",
            bool(features),
            {
                "description": "VIIRS native grid cells contributing valid Kd490 · m-1",
                "minimum": min(values) if values else None,
                "maximum": max(values) if values else None,
                "color": "#a76bd6",
            },
        )

    def clear_project_layers(self):
        self._call("clearRasterLayers")
        self.raster_layers.clear()
        self.active_raster = None
        self.overlay = None
        self.geometry = None
        self.roi = []
        self.osw_geometry = None
        self.deep_reference_geometry = None
        self.water_geometry = None
        self.domain_geometry = None
        self._points_features = []
        self.points = []
        self._point_meta = {}
        self.control_features = []
        self.validation_features = []
        self.profile_geometry = None
        self.profile_band = None
        self._call("setControls", [])
        self._call("setIdentifyLocation", None)
        self._call("resetArea")
        self._call("setOsw", None)
        self._call("setWater", None)
        self._call("setDomain", None)
        self._call("setDeepReference", None)
        self._call("setPoints", [], {})
        self._call("setProfile", None, None)
        self.noaa_features = []
        self._call("setNoaa", [])
        self.layers = {key: row for key, row in self.layers.items() if key == "basemap"}
        self.layer_order = ["basemap"]
        self.layersChanged.emit()

    def snapshot_layers(self, project):
        import hashlib

        folder = project_path(Path(project), 'cache/layers')
        folder.mkdir(parents=True, exist_ok=True)
        rows = []
        for key in self.layer_order:
            if key not in self.layers:
                continue
            row = self.layers[key]
            if key == "domain" or key.startswith(("adjust-preview:", "correction-preview:")):
                continue
            saved = {"id": key, **row}
            if key == "noaa":
                saved.update(features=getattr(self, "noaa_features", []), month=getattr(self, "noaa_month", None))
            if key in self.raster_layers:
                image, bounds, note = self.raster_layers[key]
                path = folder / (hashlib.sha256(key.encode()).hexdigest()[:24] + ".png")
                image.save(str(path), "PNG")
                saved.update(image=str(path), bounds=bounds, note=note)
            rows.append(saved)
        return rows

    def restore_layers(self, rows, project):
        for row in rows or []:
            key = row["id"]
            if key == "domain" or key.startswith(("adjust-preview:", "correction-preview:")):
                continue
            if key == "noaa":
                self.set_noaa(row.get("features", []), row.get("month"))
            if row.get("image"):
                if row.get("accepted_median") and Path(row.get("source_path", "")).is_file():
                    self.layers[key] = {k: v for k, v in row.items() if k not in ("id", "image", "bounds", "note", "features")}
                    if key not in self.layer_order:
                        self.layer_order.append(key)
                path = Path(row["image"]).resolve()
                if not path.is_relative_to(Path(project).resolve()) or not path.is_file():
                    continue
                image = QImage(str(path))
                if image.isNull():
                    continue
                self.raster_layers[key] = (image, row["bounds"], row["note"])
                self.layers[key] = {k: v for k, v in row.items() if k not in ("id", "image", "bounds", "note", "features")}
                if key not in self.layer_order:
                    self.layer_order.append(key)
                self._send_raster(key, *self.raster_layers[key])
            elif key in self.layers:
                self.set_layer_visibility(key, row["visible"])
        self.apply_layer_order()
        self.layersChanged.emit()

    def set_osw(self, geometry):
        if geometry is None:
            self.remove_layer("osw")
        else:
            self.register_layer(
                "osw",
                "OSW polygon",
                "osw",
                geometry is not None,
                {"description": "Optically shallow-water boundary", "color": "#d7b54d"},
            )
        self.osw_geometry = geometry
        self._call("setOsw", geometry)
        self.apply_layer_order()

    def clear_overlay(self):
        if self.active_raster:
            self.set_layer_visibility(self.active_raster, False)
        self.active_raster = None
        self.overlay = None
        self._call("clearOverlay")

    def set_points(self, points, heights=None, reference=None, field="ortho_h", row_indices=None):
        from ...core.studio_adapters.atl_heights import finite

        self.points = points
        stride = max(1, math.ceil(len(points) / 25000))
        heights = heights if heights is not None else [None] * len(points)
        values = [finite(v) for v in heights]
        valid = [v for v in values if v is not None]
        self._point_meta = {
            "min": min(valid) if valid else None,
            "max": max(valid) if valid else None,
            "field": field or "ortho_h",
            "reference": reference or "Height unavailable / reference unverified",
            "missing": len(points) - len(valid),
        }
        self._points_features = [
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [points[i][0], points[i][1]]},
                "properties": {
                    "row_index": row_indices[i] if row_indices is not None else i,
                    "confidence": points[i][2],
                    "height": values[i] if i < len(values) else None,
                },
            }
            for i in range(0, len(points), stride)
        ]
        if not points:
            self.remove_layer("points")
        else:
            self.register_layer(
                "points",
                "ICESat-2 · " + str(len(points)) + " points",
                "points",
                bool(points),
                {
                    "description": self._point_meta["reference"],
                    "minimum": self._point_meta["min"],
                    "maximum": self._point_meta["max"],
                    "color": "qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #d63024,stop:.25 #9baf16,stop:.5 #169b93,stop:.75 #2469d0,stop:1 #8230c8)",
                },
            )
        self._call("setPoints", self._points_features, self._point_meta)
        self.apply_layer_order()

    def showEvent(self, event):
        super().showEvent(event)
        self._resize_timer.start(0)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._resize_timer.start(0)
        self.viewChanged.emit()
