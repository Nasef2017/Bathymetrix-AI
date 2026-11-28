# -*- coding: utf-8 -*-
"""
core/atl24/aoi_utils.py
Accurate polygon geometry extraction, Counter-Clockwise (CCW) ring enforcement for
SlideRule and NASA CMR, bounding box calculation, and exact QGIS GEOS polygon containment.
Resolves the spatial-query mismatch caused by using only rectangular layer extents.
"""
from typing import Dict, List, Optional, Tuple

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsGeometry,
    QgsPoint,
)


def _signed_area_2d(pts: List[Tuple[float, float]]) -> float:
    area = 0.0
    for i in range(len(pts) - 1):
        x1, y1 = pts[i]
        x2, y2 = pts[i + 1]
        area += (x1 * y2) - (x2 * y1)
    return 0.5 * area


def _close_and_orient_ccw(coords: List[Tuple[float, float]]) -> List[Tuple[float, float]]:
    ring = [(float(x), float(y)) for x, y in coords]
    if len(ring) < 3:
        return ring
    if ring[0] != ring[-1]:
        ring.append(ring[0])
    # Positive shoelace area == Counter-Clockwise in lon/lat Cartesian space
    if _signed_area_2d(ring) < 0.0:
        ring.reverse()
    return ring


def _simplify_ring_if_dense(geom: QgsGeometry, max_vertices: int = 120) -> QgsGeometry:
    """Keep query polygons compact for HTTP API limits without altering coarse envelope."""
    total_pts = sum(len(poly[0]) for poly in (geom.asMultiPolygon() if geom.isMultipart() else [geom.asPolygon()]) if poly)
    if total_pts <= max_vertices:
        return geom
    ext = geom.boundingBox()
    tol = max(ext.width(), ext.height()) / 100.0
    if tol > 0:
        simplified = geom.simplify(tol)
        if simplified and not simplified.isEmpty():
            return simplified
    return geom


def build_wgs84_aoi(source, project) -> Dict[str, object]:
    """
    Reproject input polygon features to WGS84 (EPSG:4326) and return:
      - geometry: combined QgsGeometry in EPSG:4326 (for exact containment)
      - bbox: (lon_min, lat_min, lon_max, lat_max)
      - sliderule_poly: list of {"lon": ..., "lat": ...} dicts in CCW order
      - cmr_polygon: list of (lon, lat) tuples in CCW order
      - area_km2_approx: rough geodesic bounding-area estimate
    """
    dest_crs = QgsCoordinateReferenceSystem("EPSG:4326")
    transform = QgsCoordinateTransform(source.sourceCrs(), dest_crs, project)

    combined: Optional[QgsGeometry] = None
    for feat in source.getFeatures():
        g = feat.geometry()
        if g and not g.isEmpty():
            g_copy = QgsGeometry(g)
            if source.sourceCrs().isValid() and source.sourceCrs() != dest_crs:
                g_copy.transform(transform)
            if not g_copy.isGeosValid():
                repaired = g_copy.makeValid()
                if repaired and not repaired.isEmpty():
                    g_copy = repaired
            combined = g_copy if combined is None else combined.combine(g_copy)

    if combined is None or combined.isEmpty():
        ext = transform.transformBoundingBox(source.sourceExtent())
        ring_ccw = _close_and_orient_ccw(
            [
                (ext.xMinimum(), ext.yMinimum()),
                (ext.xMaximum(), ext.yMinimum()),
                (ext.xMaximum(), ext.yMaximum()),
                (ext.xMinimum(), ext.yMaximum()),
            ]
        )
        bbox = (ext.xMinimum(), ext.yMinimum(), ext.xMaximum(), ext.yMaximum())
    else:
        ext = combined.boundingBox()
        bbox = (ext.xMinimum(), ext.yMinimum(), ext.xMaximum(), ext.yMaximum())
        q_geom = _simplify_ring_if_dense(combined)
        outer_ring = None
        if q_geom.isMultipart():
            mp = q_geom.asMultiPolygon()
            if mp:
                # Pick largest polygon ring for API query envelope; exact containment checks all polygons
                outer_ring = max((p[0] for p in mp if p and len(p[0]) >= 3), key=lambda r: len(r), default=None)
        else:
            poly = q_geom.asPolygon()
            if poly and len(poly[0]) >= 3:
                outer_ring = poly[0]

        if outer_ring:
            ring_ccw = _close_and_orient_ccw([(pt.x(), pt.y()) for pt in outer_ring])
        else:
            ring_ccw = _close_and_orient_ccw(
                [
                    (ext.xMinimum(), ext.yMinimum()),
                    (ext.xMaximum(), ext.yMinimum()),
                    (ext.xMaximum(), ext.yMaximum()),
                    (ext.xMinimum(), ext.yMaximum()),
                ]
            )

    sliderule_poly = [{"lon": lon, "lat": lat} for lon, lat in ring_ccw]
    return {
        "geometry": combined,
        "bbox": bbox,
        "sliderule_poly": sliderule_poly,
        "cmr_polygon": ring_ccw,
    }


def filter_dataframe_by_aoi_geometry(df, aoi_geom: Optional[QgsGeometry]):
    """
    Strictly clip points to the true WGS84 AOI polygon (not just rectangular bounding box).
    Uses QgsPoint(lon, lat) matching QgsGeometryEngine.contains(QgsAbstractGeometry).
    """
    if aoi_geom is None or df is None or len(df) == 0:
        return df
    if "lon" not in df.columns or "lat" not in df.columns:
        return df

    engine = QgsGeometry.createGeometryEngine(aoi_geom.constGet())
    engine.prepareGeometry()
    keep = [
        bool(engine.contains(QgsPoint(float(lo), float(la))))
        for lo, la in zip(df["lon"].values, df["lat"].values)
    ]
    return df.loc[keep].reset_index(drop=True)
