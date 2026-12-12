"""Strict study-area footprint coverage, distinct from cloud/clear-water metrics."""
import math
from pyproj import Geod
from shapely.geometry import shape
from shapely.geometry.polygon import orient
GEOD=Geod(ellps="WGS84")
MIN_ROI_COVERAGE=95.0
def area_m2(geometry):
    if geometry.is_empty:return 0.
    if geometry.geom_type=="Polygon":return abs(GEOD.geometry_area_perimeter(orient(geometry,sign=1))[0])
    if geometry.geom_type in ("MultiPolygon","GeometryCollection"):return sum(area_m2(g) for g in geometry.geoms)
    return 0.
def footprint_coverage(roi,footprint):
    if not footprint:return None
    try:
        roi=shape(roi);footprint=shape(footprint)
        if not roi.is_valid or not footprint.is_valid:return None
        total=area_m2(roi)
        return min(100.,100*area_m2(roi.intersection(footprint))/total) if total else None
    except (TypeError,ValueError):return None
def qualifies(value):
    return value is not None and math.isfinite(value) and value>MIN_ROI_COVERAGE
def eligible(item):
    if not qualifies(item.get("_roi_coverage_percent")):return False
    verified=item.get("_preview_valid_percent")
    return verified is None or qualifies(verified)
def annotate(items,roi):
    for item in items:item["_roi_coverage_percent"]=footprint_coverage(roi,item.get("geometry"))
    return items
