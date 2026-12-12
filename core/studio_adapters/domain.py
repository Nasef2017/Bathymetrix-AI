"""One explicit intersection domain for accepted optional masks."""
from .runtime_paths import project_path
import json,hashlib
from pathlib import Path
from pyproj import CRS,Transformer
from shapely.geometry import shape,mapping
from shapely.ops import transform
from shapely import wkt as shapely_wkt


def _parse_qgs_crs(qgs_crs_cls, value):
    if isinstance(value, int):
        return qgs_crs_cls.fromEpsgId(value)
    text = str(value).strip()
    if text.upper().startswith('EPSG:') and text[5:].isdigit():
        return qgs_crs_cls.fromEpsgId(int(text[5:]))
    parsed = qgs_crs_cls()
    if parsed.createFromWkt(text):
        return parsed
    return qgs_crs_cls(text)


def _reproject_geom(geom, source, target):
    try:
        from qgis.core import QgsApplication, QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsGeometry, QgsProject
        from ...qgis_interface.studio.qt_compat import QThread
        app = QgsApplication.instance()
        if app is not None and QThread.currentThread() == app.thread():
            src_qgs = _parse_qgs_crs(QgsCoordinateReferenceSystem, source)
            dst_qgs = _parse_qgs_crs(QgsCoordinateReferenceSystem, target)
            if src_qgs.isValid() and dst_qgs.isValid():
                if src_qgs == dst_qgs:
                    return geom
                qgeom = QgsGeometry.fromWkt(geom.wkt)
                if not qgeom.isEmpty():
                    res = qgeom.transform(QgsCoordinateTransform(src_qgs, dst_qgs, QgsProject.instance()))
                    if int(res) == 0:
                        return shapely_wkt.loads(qgeom.asWkt())
    except Exception:
        pass
    if CRS.from_user_input(source) != CRS.from_user_input(target):
        return transform(Transformer.from_crs(source, target, always_xy=True).transform, geom)
    return geom


def _transform_xy(x, y, source, target):
    try:
        from qgis.core import QgsApplication, QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsPointXY, QgsProject
        from ...qgis_interface.studio.qt_compat import QThread
        app = QgsApplication.instance()
        if app is not None and QThread.currentThread() == app.thread():
            src_qgs = _parse_qgs_crs(QgsCoordinateReferenceSystem, source)
            dst_qgs = _parse_qgs_crs(QgsCoordinateReferenceSystem, target)
            if src_qgs.isValid() and dst_qgs.isValid():
                if src_qgs == dst_qgs:
                    return float(x), float(y)
                pt = QgsCoordinateTransform(src_qgs, dst_qgs, QgsProject.instance()).transform(QgsPointXY(float(x), float(y)))
                return float(pt.x()), float(pt.y())
    except Exception:
        pass
    if CRS.from_user_input(source) != CRS.from_user_input(target):
        return Transformer.from_crs(source, target, always_xy=True).transform(float(x), float(y))
    return float(x), float(y)


def geometry(path,crs=4326):
    data=json.loads(Path(path).read_text(encoding='utf-8'));source=data.get('crs',{}).get('properties',{}).get('name')
    if not source:raise ValueError('Mask polygon CRS missing')
    geom=shape(data['features'][0]['geometry'])
    if geom.is_empty or not geom.is_valid or geom.geom_type not in ('Polygon','MultiPolygon'):raise ValueError('Invalid mask polygon')
    return _reproject_geom(geom, source, crs)

def water_polygon(data,root):
    state=data.get('water') or {}
    if not state.get('accepted'):raise ValueError('Accept a water polygon or disable Water Masking')
    root=Path(root).resolve();folder=Path(state['run']).resolve()
    if not folder.is_relative_to(project_path(root, 'derived/water')):raise ValueError('Water result outside this project')
    manifest=json.loads((folder/'water.json').read_text(encoding='utf-8'))
    rows=[(v['path'],v['sha256'],v.get('use',True),v.get('spectral',{}).get('identity')) for v in data.get('composites',[])]
    signature=hashlib.sha256(json.dumps(dict(roi=data['area'],records=rows),sort_keys=True).encode()).hexdigest()
    if state.get('signature')!=signature or manifest.get('signature')!=signature or not manifest.get('accepted'):raise ValueError('Water review no longer matches monthly inputs')
    path=Path(manifest['polygon_path']).resolve()
    if not path.is_relative_to(folder) or hashlib.sha256(path.read_bytes()).hexdigest()!=manifest['polygon_sha256']:raise ValueError('Accepted water polygon changed')
    return path

def intersection(data,root,*,use_water,use_osw,osw_path=None):
    domain=shape(data['area'])
    if use_water:domain=domain.intersection(geometry(water_polygon(data,root)))
    if use_osw:
        if osw_path is None:
            state=data.get('osw') or {}
            if not state.get('accepted'):raise ValueError('Accept OSW or disable it')
            osw_path=Path(state['run'])/'accepted/polygon.geojson'
        domain=domain.intersection(geometry(osw_path))
    if domain.is_empty or domain.area==0:raise ValueError('Approved masks have an empty intersection with the study area')
    if not domain.is_valid:raise ValueError('Combined processing domain is invalid')
    return domain
