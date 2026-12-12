# -*- coding: utf-8 -*-
"""
qgis_interface/studio/canvas_map_backend.py

Native QGIS QgsMapCanvas + OpenStreetMap XYZ raster fallback backend implementing
the full MapWidget interaction, overlay, drawing, identify, profile, legend, and
layer-order contract in isolated EPSG:3857 display space without touching QGIS's
main QgsProject or Studio's scientific CRS.
"""

import math
from typing import Any, Dict, List, Optional, Tuple

from pyproj import Transformer

from .qt_compat import (
    QColor,
    QFrame,
    QHBoxLayout,
    QImage,
    QLabel,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPointF,
    QRectF,
    QSizePolicy,
    Qt,
    QToolTip,
    QVBoxLayout,
    QWidget,
    Signal,
)

try:
    from qgis.core import (
        QgsCoordinateReferenceSystem,
        QgsCoordinateTransform,
        QgsPointXY,
        QgsProject,
        QgsRasterLayer,
        QgsRectangle,
        QgsWkbTypes,
    )
    from qgis.gui import (
        QgsMapCanvas,
        QgsMapCanvasItem,
        QgsMapTool,
        QgsMapToolPan,
        QgsRubberBand,
    )

    _QGIS_CANVAS_AVAILABLE = True
except Exception:
    _QGIS_CANVAS_AVAILABLE = False
    QgsMapCanvas = None  # type: ignore
    QgsMapCanvasItem = object  # type: ignore
    QgsMapTool = object  # type: ignore


_MERCATOR_HALF = 20037508.342789244
_T_4326_TO_3857 = Transformer.from_crs(4326, 3857, always_xy=True)
_T_3857_TO_4326 = Transformer.from_crs(3857, 4326, always_xy=True)


def _clamp_lat(lat: float) -> float:
    return max(-85.0511, min(85.0511, float(lat)))


def _lonlat_to_3857(lon: float, lat: float) -> Tuple[float, float]:
    return _T_4326_TO_3857.transform(float(lon), _clamp_lat(lat))


def _3857_to_lonlat(x: float, y: float) -> Tuple[float, float]:
    lon, lat = _T_3857_TO_4326.transform(float(x), float(y))
    return max(-180.0, min(180.0, float(lon))), max(-85.0511, min(85.0511, float(lat)))


def _zoom_from_extent(rect_width_m: float, pixel_width: int) -> float:
    px = max(1, int(pixel_width or 600))
    if rect_width_m <= 0:
        return 5.0
    world_w = _MERCATOR_HALF * 2.0
    ratio = (world_w * (px / 256.0)) / max(1e-3, rect_width_m)
    z = math.log2(max(1e-6, ratio))
    return max(1.0, min(19.0, z))


def _height_color(val: Optional[float], vmin: Optional[float], vmax: Optional[float]) -> QColor:
    if val is None or vmin is None or vmax is None or not math.isfinite(val):
        return QColor("#777777")
    if vmax <= vmin:
        return QColor("#169b93")
    t = max(0.0, min(1.0, (val - vmin) / (vmax - vmin)))
    stops = [
        (0.0, QColor("#d63024")),
        (0.25, QColor("#9baf16")),
        (0.5, QColor("#169b93")),
        (0.75, QColor("#2469d0")),
        (1.0, QColor("#8230c8")),
    ]
    for i in range(len(stops) - 1):
        t0, c0 = stops[i]
        t1, c1 = stops[i + 1]
        if t <= t1:
            u = (t - t0) / max(1e-9, t1 - t0)
            r = int(round(c0.red() + (c1.red() - c0.red()) * u))
            g = int(round(c0.green() + (c1.green() - c0.green()) * u))
            b = int(round(c0.blue() + (c1.blue() - c0.blue()) * u))
            return QColor(r, g, b)
    return QColor("#8230c8")


if _QGIS_CANVAS_AVAILABLE:

    class _GeoPixmapItem(QgsMapCanvasItem):
        """Displays EPSG:3857 bounds using item-local painter coordinates."""

        def __init__(self, canvas: QgsMapCanvas):
            super().__init__(canvas)
            self._image: Optional[QImage] = None
            self._pixmap: Optional[QPixmap] = None
            self._bounds: Optional[Tuple[float, float, float, float]] = None

        def set_data(self, image: Optional[QImage], bounds: Optional[Tuple[float, float, float, float]]) -> None:
            self._image = None
            self._pixmap = QPixmap.fromImage(image) if image is not None and not image.isNull() else None
            self._bounds = tuple(map(float, bounds)) if bounds is not None else None
            self.updatePosition()

        def updatePosition(self):
            if self._bounds is None or self._pixmap is None:
                self.setRect(QgsRectangle())
                return
            xmin, ymin, xmax, ymax = self._bounds
            self.setRect(QgsRectangle(xmin, ymin, xmax, ymax))

        def paint(self, painter: QPainter, option=None, widget=None):
            if self._pixmap is None or self._bounds is None:
                return
            xmin, ymin, xmax, ymax = self._bounds
            tl = self.mapFromScene(self.toCanvasCoordinates(QgsPointXY(xmin, ymax)))
            br = self.mapFromScene(self.toCanvasCoordinates(QgsPointXY(xmax, ymin)))
            rect = QRectF(tl, br).normalized()
            if rect.width() < 0.5 or rect.height() < 0.5:
                return
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
            painter.drawPixmap(rect, self._pixmap, QRectF(self._pixmap.rect()))
            painter.restore()

    class _VectorGeometryItem(QgsMapCanvasItem):
        """Renders WGS84 geometry with scene positions converted to item-local points."""

        def __init__(
            self,
            canvas: QgsMapCanvas,
            stroke_color: str = "#1375be",
            stroke_width: float = 2.0,
            fill_color: Optional[str] = None,
            fill_opacity: float = 0.25,
            dashed: bool = False,
        ):
            super().__init__(canvas)
            self._geoms: List[dict] = []
            self._stroke = QColor(stroke_color)
            self._stroke_width = float(stroke_width)
            self._fill = QColor(fill_color) if fill_color else None
            self._fill_opacity = float(fill_opacity)
            self._dashed = dashed

        def set_style(self, fill_color: Optional[str] = None, fill_opacity: Optional[float] = None) -> None:
            if fill_color is not None:
                self._fill = QColor(fill_color)
            if fill_opacity is not None:
                self._fill_opacity = float(fill_opacity)
            self.update()

        def set_geometries(self, geoms: List[dict]) -> None:
            self._geoms = list(geoms or [])
            self.updatePosition()
            self.update()

        def updatePosition(self):
            if not self._geoms:
                self.setRect(QgsRectangle())
                return
            xs: List[float] = []
            ys: List[float] = []
            for g in self._geoms:
                for ring in self._iter_coord_seqs(g):
                    for pt in ring:
                        mx, my = _lonlat_to_3857(pt[0], pt[1])
                        xs.append(mx)
                        ys.append(my)
            if xs and ys:
                self.setRect(QgsRectangle(min(xs), min(ys), max(xs), max(ys)))
            else:
                self.setRect(QgsRectangle())

        @staticmethod
        def _iter_coord_seqs(geom: Optional[dict]):
            if not geom:
                return
            gtype = geom.get("type")
            coords = geom.get("coordinates") or []
            if gtype == "Polygon":
                for ring in coords:
                    yield ring
            elif gtype == "MultiPolygon":
                for poly in coords:
                    for ring in poly:
                        yield ring
            elif gtype == "LineString":
                yield coords
            elif gtype == "MultiLineString":
                for line in coords:
                    yield line
            elif gtype == "GeometryCollection":
                for sub in geom.get("geometries") or []:
                    yield from _VectorGeometryItem._iter_coord_seqs(sub)

        def paint(self, painter: QPainter, option=None, widget=None):
            if not self._geoms:
                return
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            pen = QPen(self._stroke, self._stroke_width)
            if self._dashed:
                pen.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(pen)

            fill_qcolor = None
            if self._fill is not None:
                fill_qcolor = QColor(self._fill)
                fill_qcolor.setAlphaF(max(0.0, min(1.0, self._fill_opacity)))

            for g in self._geoms:
                gtype = (g or {}).get("type", "")
                if gtype in ("Polygon", "MultiPolygon", "GeometryCollection"):
                    path = QPainterPath()
                    for seq in self._iter_coord_seqs(g):
                        if len(seq) < 2:
                            continue
                        first = self.mapFromScene(self.toCanvasCoordinates(QgsPointXY(*_lonlat_to_3857(seq[0][0], seq[0][1]))))
                        path.moveTo(first)
                        for pt in seq[1:]:
                            cpt = self.mapFromScene(self.toCanvasCoordinates(QgsPointXY(*_lonlat_to_3857(pt[0], pt[1]))))
                            path.lineTo(cpt)
                        path.closeSubpath()
                    if fill_qcolor is not None:
                        painter.fillPath(path, fill_qcolor)
                    painter.drawPath(path)
                else:
                    for seq in self._iter_coord_seqs(g):
                        if len(seq) < 2:
                            continue
                        path = QPainterPath()
                        first = self.mapFromScene(self.toCanvasCoordinates(QgsPointXY(*_lonlat_to_3857(seq[0][0], seq[0][1]))))
                        path.moveTo(first)
                        for pt in seq[1:]:
                            cpt = self.mapFromScene(self.toCanvasCoordinates(QgsPointXY(*_lonlat_to_3857(pt[0], pt[1]))))
                            path.lineTo(cpt)
                        painter.drawPath(path)
            painter.restore()

    class _PointCollectionItem(QgsMapCanvasItem):
        """Paints item-local points; hit tests continue to use canvas coordinates."""

        def __init__(
            self,
            canvas: QgsMapCanvas,
            radius: float = 3.5,
            fixed_color: Optional[str] = None,
            stroke_color: str = "#ffffff",
            stroke_width: float = 0.8,
        ):
            super().__init__(canvas)
            self._features: List[dict] = []
            self._canvas = canvas
            self._meta: dict = {}
            self._cached_xy: List[Tuple[float, float, QColor]] = []
            self._cached_features: List[dict] = []
            self._radius = float(radius)
            self._fixed_color = QColor(fixed_color) if fixed_color else None
            self._stroke = QColor(stroke_color)
            self._stroke_width = float(stroke_width)

        def set_features(self, features: List[dict], meta: Optional[dict] = None) -> None:
            self._features = list(features or [])
            self._meta = dict(meta or {})
            vmin = self._meta.get("min")
            vmax = self._meta.get("max")
            self._cached_xy = []
            self._cached_features = []
            xs: List[float] = []
            ys: List[float] = []
            for feat in self._features:
                coords = ((feat.get("geometry") or {}).get("coordinates") or [])
                if len(coords) < 2:
                    continue
                mx, my = _lonlat_to_3857(coords[0], coords[1])
                xs.append(mx)
                ys.append(my)
                if self._fixed_color is not None:
                    color = self._fixed_color
                else:
                    h = (feat.get("properties") or {}).get("height")
                    try:
                        hval = float(h) if h is not None else None
                    except (TypeError, ValueError):
                        hval = None
                    color = _height_color(hval, vmin, vmax)
                self._cached_xy.append((mx, my, color))
                self._cached_features.append(feat)
            self.updatePosition()
            self.update()

        def updatePosition(self):
            if self._cached_xy:
                xs, ys, _ = zip(*self._cached_xy)
                padding = (self._radius + self._stroke_width + 1.0) * self._canvas.mapUnitsPerPixel()
                self.setRect(QgsRectangle(min(xs)-padding, min(ys)-padding, max(xs)+padding, max(ys)+padding))
            else:
                self.setRect(QgsRectangle())

        def hit_test(self, canvas_pt: QPointF, tol_px: float = 7.0) -> List[dict]:
            hits: List[dict] = []
            r2 = tol_px * tol_px
            for feat, (mx, my, _) in zip(self._cached_features, self._cached_xy):
                cpt = self.toCanvasCoordinates(QgsPointXY(mx, my))
                dx = cpt.x() - canvas_pt.x()
                dy = cpt.y() - canvas_pt.y()
                if dx * dx + dy * dy <= r2:
                    props = dict(feat.get("properties") or {})
                    coords = (feat.get("geometry") or {}).get("coordinates") or []
                    if len(coords) >= 2:
                        props.setdefault("longitude", coords[0])
                        props.setdefault("latitude", coords[1])
                    hits.append(props)
            return hits

        def paint(self, painter: QPainter, option=None, widget=None):
            if not self._cached_xy:
                return
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setPen(QPen(self._stroke, self._stroke_width))
            r = self._radius
            for mx, my, color in self._cached_xy:
                cpt = self.mapFromScene(self.toCanvasCoordinates(QgsPointXY(mx, my)))
                painter.setBrush(color)
                painter.drawEllipse(cpt, r, r)
            painter.restore()

    class _DrawMapTool(QgsMapTool):
        """Interactive vertex drawing for Study polygon, Deep Reference, and Profile A-B."""

        def __init__(self, canvas: QgsMapCanvas, backend: "QgsMapCanvasOsmBackend", mode: str = "study"):
            super().__init__(canvas)
            self._backend = backend
            self._mode = mode
            self._is_line = mode == "profile"
            geom_type = QgsWkbTypes.GeometryType.LineGeometry if self._is_line else QgsWkbTypes.GeometryType.PolygonGeometry
            self._band = QgsRubberBand(canvas, geom_type)
            color = QColor("#a64da4" if self._is_line else "#e59a20")
            self._band.setColor(color)
            self._band.setWidth(2)
            fill = QColor(color)
            fill.setAlpha(45)
            if not self._is_line:
                self._band.setFillColor(fill)
            self._vertices: List[Tuple[float, float]] = []
            self.setCursor(Qt.CursorShape.CrossCursor)

        def canvasPressEvent(self, event):
            btn = event.button()
            if btn == Qt.MouseButton.RightButton:
                self.cancel()
                return
            if btn != Qt.MouseButton.LeftButton:
                return
            map_pt = self.toMapCoordinates(event.pos())
            lon, lat = _3857_to_lonlat(map_pt.x(), map_pt.y())
            if not self._vertices or (abs(self._vertices[-1][0] - lon) + abs(self._vertices[-1][1] - lat) > 1e-10):
                self._vertices.append((lon, lat))
                self._band.addPoint(QgsPointXY(map_pt.x(), map_pt.y()), True)

        def canvasMoveEvent(self, event):
            if self._vertices:
                map_pt = self.toMapCoordinates(event.pos())
                self._band.movePoint(map_pt)

        def canvasDoubleClickEvent(self, event):
            if event.button() != Qt.MouseButton.LeftButton:
                return
            if self._is_line:
                if len(self._vertices) < 2:
                    return
                coords = [[float(lon), float(lat)] for lon, lat in self._vertices]
                mode = self._mode
                self._cleanup()
                self._backend.owner.toolChanged.emit("pan")
                self._backend.owner.profileDrawn.emit({"type": "LineString", "coordinates": coords})
                return
            if len(self._vertices) < 3:
                return
            ring = [[float(lon), float(lat)] for lon, lat in self._vertices]
            ring.append(ring[0])
            mode = self._mode
            self._cleanup()
            self._backend.owner.toolChanged.emit("pan")
            payload = {"type": "Polygon", "coordinates": [ring]}
            if mode == "deep_reference":
                self._backend.owner.deepReferenceDrawn.emit(payload)
            else:
                self._backend.owner.polygonDrawn.emit(payload)

        def keyPressEvent(self, event):
            if event.key() == Qt.Key.Key_Escape:
                self.cancel()

        def cancel(self):
            self._cleanup()
            self._backend.owner.toolChanged.emit("identify" if self._backend._identify else "pan")

        def _cleanup(self):
            self._vertices.clear()
            self._band.reset(QgsWkbTypes.GeometryType.LineGeometry if self._is_line else QgsWkbTypes.GeometryType.PolygonGeometry)
            self._backend._restore_default_tool()

        def deactivate(self):
            try:
                self._band.reset()
            except Exception:
                pass
            super().deactivate()

    class _IdentifyMapTool(QgsMapTool):
        """Interactive Info click inspector querying visible vector points & active rasters."""

        def __init__(self, canvas: QgsMapCanvas, backend: "QgsMapCanvasOsmBackend"):
            super().__init__(canvas)
            self._backend = backend
            self.setCursor(Qt.CursorShape.WhatsThisCursor)

        def canvasReleaseEvent(self, event):
            if event.button() != Qt.MouseButton.LeftButton:
                return
            map_pt = self.toMapCoordinates(event.pos())
            lon, lat = _3857_to_lonlat(map_pt.x(), map_pt.y())
            payload = self._backend.collect_identify_payload(event.pos(), lon, lat)
            self._backend.owner.identifyRequested.emit(payload)

        def keyPressEvent(self, event):
            if event.key() == Qt.Key.Key_Escape:
                self._backend.owner.set_identify(False)


class QgsMapCanvasOsmBackend(QWidget):
    """
    Native QGIS QgsMapCanvas OSM raster tile fallback implementing full parity
    with Studio's interactive MapLibre adapter.
    """

    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self._identify = False
        self._language = "en"
        self._active_draw_tool = None
        self._raster_items: Dict[str, _GeoPixmapItem] = {}
        self._vector_items: Dict[str, Any] = {}
        self._syncing_view = False
        self.vector_ready = False
        self._vector_job = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        from .qt_compat import QSizePolicy
        self.setMinimumSize(0, 0)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        self.canvas = QgsMapCanvas(self)
        self.canvas.setObjectName("BathymetrixStudioQgsCanvas")
        self.canvas.setMinimumSize(0, 0)
        self.canvas.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        self.canvas.setCanvasColor(QColor("#e9f0f7"))
        self.canvas.enableAntiAliasing(True)
        try:
            self.canvas.setDestinationCrs(QgsCoordinateReferenceSystem("EPSG:3857"))
        except Exception:
            pass
        layout.addWidget(self.canvas, 1)

        # Isolated XYZ OSM raster basemap (not registered in QgsProject.instance())
        self._osm_layer = None
        try:
            xyz_uri = "type=xyz&url=https://tile.openstreetmap.org/{z}/{x}/{y}.png&zmax=19&zmin=0"
            layer = QgsRasterLayer(xyz_uri, "OpenStreetMap", "wms")
            if layer.isValid():
                self._osm_layer = layer
                self.canvas.setLayers([self._osm_layer])
        except Exception:
            self._osm_layer = None

        # Pan & Identify tools
        self._pan_tool = QgsMapToolPan(self.canvas)
        self._identify_tool = _IdentifyMapTool(self.canvas, self)
        self.canvas.setMapTool(self._pan_tool)

        # Vector canvas items mapped cleanly to layer keys
        self._study_item = _VectorGeometryItem(self.canvas, "#1375be", 2.0, None, 0.0)
        self._water_item = _VectorGeometryItem(self.canvas, "#2878d0", 1.4, "#2878d0", 0.25)
        self._osw_item = _VectorGeometryItem(self.canvas, "#d7b54d", 1.0, "#e8c55a", 0.25)
        self._deep_item = _VectorGeometryItem(self.canvas, "#d83ec2", 1.5, None, 0.0, dashed=True)
        self._noaa_item = _VectorGeometryItem(self.canvas, "#a76bd6", 1.3, "#a76bd6", 0.12)
        self._profile_band_item = _VectorGeometryItem(self.canvas, "#a64da4", 0.8, "#a64da4", 0.08)
        self._profile_line_item = _VectorGeometryItem(self.canvas, "#a64da4", 2.2, None, 0.0)
        self._points_item = _PointCollectionItem(self.canvas, radius=3.5)
        self._controls_item = _PointCollectionItem(self.canvas, radius=5.0, fixed_color="#ed8b23")
        self._validation_item = _PointCollectionItem(self.canvas, radius=4.5, fixed_color="#237d58")
        self._identify_marker = _PointCollectionItem(self.canvas, radius=6.0, fixed_color="#ffffff", stroke_color="#176fc0", stroke_width=2.0)

        self._vector_items = {
            "study": self._study_item,
            "water": self._water_item,
            "osw": self._osw_item,
            "deep": self._deep_item,
            "noaa": self._noaa_item,
            "points": self._points_item,
            "controls": self._controls_item,
            "validation": self._validation_item,
        }
        self._identify_marker.setZValue(900)
        self._profile_band_item.setZValue(850)
        self._profile_line_item.setZValue(860)

        # Compact attribution & honest raster limitation strip
        footer = QFrame(self)
        footer.setStyleSheet("QFrame {background:#f8fafc;border-top:1px solid #d5dfeb} QLabel {font-size:11px;color:#475569}")
        fbar = QHBoxLayout(footer)
        fbar.setContentsMargins(6, 2, 6, 2)
        self._note_label = QLabel("© OpenStreetMap")
        self._note_label.setWordWrap(True)
        fbar.addWidget(self._note_label, 1)
        layout.addWidget(footer)

        self.canvas.extentsChanged.connect(self._on_extents_changed)
        if not getattr(owner,'headless',False):
            from .native_vector_basemap import TileJsonJob
            from .qt_compat import QThreadPool
            self._vector_job=TileJsonJob(owner._cache)
            self._vector_job.signals.ready.connect(self.configure_vector_basemap)
            self._vector_job.signals.failed.connect(self._vector_failed)
            QThreadPool.globalInstance().start(self._vector_job)

    def configure_vector_basemap(self,tilejson):
        from .native_vector_basemap import make_layer
        try:
            vector=make_layer(tilejson,self._language)
            self._osm_layer=vector;self.vector_ready=True
            visible=self.owner.layers.get('basemap',{}).get('visible',True)
            self.canvas.setLayers([vector] if visible else [])
            self.set_language(self._language);self.canvas.refresh()
            self.owner.diag_bar.hide()
            self.owner.backendChanged.emit('qgs_canvas_osm')
        except Exception as exc:self._vector_failed(str(exc))

    def _vector_failed(self,message):
        self.owner.notice.emit('Vector basemap unavailable: '+message)
        self.owner._update_diag_banner('Multilingual vector map could not load. Raster basemap retained; check the connection and reopen Studio.',can_retry=False)

    def _on_extents_changed(self) -> None:
        if self._syncing_view:
            return
        ext = self.canvas.extent()
        if ext.isEmpty():
            return
        cx = (ext.xMinimum() + ext.xMaximum()) / 2.0
        cy = (ext.yMinimum() + ext.yMaximum()) / 2.0
        lon, lat = _3857_to_lonlat(cx, cy)
        z = _zoom_from_extent(ext.width(), self.canvas.width())
        from .map_widget import world
        self.owner.zoom = z
        self.owner.center = world(lon, lat, z)
        self.owner.viewChanged.emit()

    def _restore_default_tool(self) -> None:
        self._active_draw_tool = None
        if self._identify:
            self.canvas.setMapTool(self._identify_tool)
        else:
            self.canvas.setMapTool(self._pan_tool)

    def set_language(self, code: str) -> None:
        self._language = code
        if self.vector_ready:
            from .native_vector_basemap import set_label_language
            set_label_language(self._osm_layer,code)
            self._note_label.setText(f"© OpenStreetMap ({code})")
            self.canvas.refresh()
            return
        self._note_label.setText(f"© OpenStreetMap ({code}) · Raster")

    def set_view(self, lon: float, lat: float, zoom: float) -> None:
        mx, my = _lonlat_to_3857(lon, lat)
        w_px = max(256, self.canvas.width() or 800)
        h_px = max(256, self.canvas.height() or 500)
        m_per_px = (_MERCATOR_HALF * 2.0) / (256.0 * (2.0 ** max(1.0, float(zoom))))
        half_w = (w_px * m_per_px) / 2.0
        half_h = (h_px * m_per_px) / 2.0
        self._syncing_view = True
        try:
            self.canvas.setExtent(QgsRectangle(mx - half_w, my - half_h, mx + half_w, my + half_h))
            self.canvas.refresh()
        finally:
            self._syncing_view = False

    def set_identify(self, enabled: bool) -> None:
        self._identify = bool(enabled)
        if not self._identify:
            self._identify_marker.set_features([])
        if self._active_draw_tool is None:
            self.canvas.setMapTool(self._identify_tool if self._identify else self._pan_tool)

    def set_identify_location(self, point: Optional[List[float]]) -> None:
        if not point or not self._identify:
            self._identify_marker.set_features([])
            return
        self._identify_marker.set_features([{"type": "Feature", "geometry": {"type": "Point", "coordinates": point}, "properties": {}}])

    def begin_draw(self, mode: str = "study") -> None:
        self._identify = False
        self._identify_marker.set_features([])
        self.owner.toolChanged.emit("profile" if mode == "profile" else "draw")
        tool = _DrawMapTool(self.canvas, self, mode=mode)
        self._active_draw_tool = tool
        self.canvas.setMapTool(tool)

    def cancel_drawing(self) -> None:
        if self._active_draw_tool is not None:
            self._active_draw_tool.cancel()

    def set_roi(self, geometry: Optional[dict]) -> None:
        self._study_item.set_geometries([geometry] if geometry else [])

    def set_osw(self, geometry: Optional[dict]) -> None:
        self._osw_item.set_geometries([geometry] if geometry else [])

    def set_water(self, geometry: Optional[dict]) -> None:
        self._water_item.set_geometries([geometry] if geometry else [])

    def set_deep_reference(self, geometry: Optional[dict]) -> None:
        self._deep_item.set_geometries([geometry] if geometry else [])

    def set_noaa(self, features: List[dict]) -> None:
        geoms = [f.get("geometry") for f in (features or []) if f.get("geometry")]
        self._noaa_item.set_geometries(geoms)

    def set_points(self, features: List[dict], meta: Optional[dict] = None) -> None:
        self._points_item.set_features(features, meta)

    def set_controls(self, features: List[dict]) -> None:
        self._controls_item.set_features(features)

    def set_validation(self, features: List[dict]) -> None:
        self._validation_item.set_features(features)

    def set_profile(self, geometry: Optional[dict], band: Optional[dict] = None) -> None:
        self._profile_line_item.set_geometries([geometry] if geometry else [])
        self._profile_band_item.set_geometries([band] if band else [])

    def set_raster_layer(self, key: str, image: QImage, bounds: Tuple[float, float, float, float], note: str, visible: bool = True) -> None:
        item = self._raster_items.get(key)
        if item is None:
            item = _GeoPixmapItem(self.canvas)
            self._raster_items[key] = item
        item.set_data(image, bounds)
        item.setVisible(bool(visible))
        self.canvas.refresh()

    def remove_raster_layer(self, key: str) -> None:
        item = self._raster_items.pop(key, None)
        if item is not None:
            try:
                self.canvas.scene().removeItem(item)
            except Exception:
                pass
            self.canvas.refresh()

    def clear_raster_layers(self) -> None:
        for key in list(self._raster_items.keys()):
            self.remove_raster_layer(key)

    def set_layer_visibility(self, key: str, kind: str, visible: bool) -> None:
        vis = bool(visible)
        if kind == "basemap":
            if self._osm_layer is not None:
                self.canvas.setLayers([self._osm_layer] if vis else [])
                self.canvas.refresh()
            return
        if kind == "raster":
            item = self._raster_items.get(key)
            if item is not None:
                item.setVisible(vis)
                self.canvas.refresh()
            return
        item = self._vector_items.get(kind)
        if item is not None:
            item.setVisible(vis)
            self.canvas.refresh()

    def apply_layer_order(self, order_rows: List[dict]) -> None:
        z = 10.0
        for row in order_rows:
            key = row["id"]
            kind = row["kind"]
            if kind == "raster" and key in self._raster_items:
                self._raster_items[key].setZValue(z)
            elif kind in self._vector_items:
                self._vector_items[kind].setZValue(z)
            z += 1.0
        self.canvas.refresh()

    def set_polygon_style(self, opacity: float, water: str, osw: str) -> None:
        self._water_item.set_style(fill_color=water, fill_opacity=opacity)
        self._osw_item.set_style(fill_color=osw, fill_opacity=opacity)

    def collect_identify_payload(self, pos, lon: float, lat: float) -> dict:
        layers = self.owner.layers
        pt_f = QPointF(pos)
        points = self._points_item.hit_test(pt_f) if (layers.get("points", {}).get("visible")) else []
        controls = self._controls_item.hit_test(pt_f) if (layers.get("controls", {}).get("visible")) else []
        validation = self._validation_item.hit_test(pt_f) if (layers.get("validation", {}).get("visible")) else []
        mx, my = _lonlat_to_3857(lon, lat)
        rasters = []
        for key in reversed(self.owner.layer_order):
            row = layers.get(key, {})
            if row.get("kind") == "raster" and row.get("visible") and key in self.owner.raster_layers:
                _, bounds, _ = self.owner.raster_layers[key]
                if bounds[0] <= mx <= bounds[2] and bounds[1] <= my <= bounds[3]:
                    rasters.append(key)
        return {
            "coordinate": [lon, lat],
            "points": points,
            "rasters": rasters,
            "controls": controls,
            "validation": validation,
        }

    def sync_all_from_owner(self) -> None:
        from .display_style import FILL_OPACITY, OSW_COLOR, WATER_COLOR
        from .map_widget import geographic

        self.set_polygon_style(FILL_OPACITY, WATER_COLOR, OSW_COLOR)
        self.set_language(self.owner.language)
        self.set_identify(self.owner._identify)
        lon, lat = geographic(*self.owner.center, self.owner.zoom)
        self.set_view(lon, lat, self.owner.zoom)
        self.set_roi(self.owner.geometry)
        self.set_points(self.owner._points_features, self.owner._point_meta)
        for key, (image, bounds, note) in list(self.owner.raster_layers.items()):
            vis = self.owner.layers.get(key, {}).get("visible", True)
            self.set_raster_layer(key, image, bounds, note, visible=vis)
        self.set_osw(self.owner.osw_geometry)
        self.set_deep_reference(self.owner.deep_reference_geometry)
        self.set_water(getattr(self.owner, "water_geometry", None))
        self.set_noaa(getattr(self.owner, "noaa_features", []))
        self.set_controls(getattr(self.owner, "control_features", []))
        self.set_validation(getattr(self.owner, "validation_features", []))
        for key, row in self.owner.layers.items():
            self.set_layer_visibility(key, row["kind"], row["visible"])
        order = [dict(id=k, kind=self.owner.layers[k]["kind"]) for k in self.owner.layer_order if k in self.owner.layers]
        self.apply_layer_order(order)
