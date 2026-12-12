from dataclasses import dataclass
import json
from pathlib import Path
from pyproj import CRS, Transformer
from pyproj.aoi import AreaOfInterest
from pyproj.database import query_utm_crs_info
from shapely.geometry import shape, mapping
from shapely.ops import transform, unary_union

@dataclass
class Area:
    wgs84: dict
    utm: dict
    epsg: int
    warnings: list

def area_from_geometry(geometry, source_crs='EPSG:4326'):
    if not source_crs:
        raise ValueError('The source CRS is required; coordinates cannot be guessed.')
    original = shape(geometry)
    if original.geom_type not in ('Polygon', 'MultiPolygon') or original.is_empty or not original.is_valid:
        raise ValueError('Select a nonempty, valid polygon or multipolygon.')
    to_wgs = Transformer.from_crs(CRS.from_user_input(source_crs), 4326, always_xy=True)
    polygon = transform(to_wgs.transform, original)
    west, south, east, north = polygon.bounds
    if not (-180 <= west <= east <= 180 and -80 <= south <= north <= 84):
        raise ValueError('ROI is outside the supported UTM latitude/longitude range.')
    if east-west > 180:
        raise ValueError('Split an antimeridian-crossing ROI before selecting UTM.')
    center = polygon.representative_point()
    choices = query_utm_crs_info(datum_name='WGS 84', area_of_interest=AreaOfInterest(center.x, center.y, center.x, center.y))
    choices = [c for c in choices if ('North' if center.y >= 0 else 'South') in c.name or c.name.endswith('N' if center.y >= 0 else 'S')]
    if not choices:
        raise ValueError('No supported WGS84 UTM CRS found for this ROI.')
    # At a zone boundary choose the candidate whose central meridian is closest.
    best = min(choices, key=lambda c: abs((int(c.code)%100)*6-183-center.x))
    epsg = int(best.code)
    warnings = []
    area = CRS.from_epsg(epsg).area_of_use
    if west < area.west or east > area.east:
        warnings.append('ROI crosses the selected UTM zone boundary. Review projection suitability or split the ROI.')
    if south < 0 < north:
        warnings.append('ROI crosses the equator. Review hemisphere and projection suitability.')
    if east-west > 6 or north-south > 6:
        warnings.append('Large ROI: a single UTM zone may not be suitable for the whole region.')
    projected = transform(Transformer.from_crs(4326, epsg, always_xy=True).transform, polygon)
    return Area(mapping(polygon), mapping(projected), epsg, warnings)

def load_area(path):
    path = Path(path)
    if path.suffix.lower() in ('.json', '.geojson'):
        data = json.loads(path.read_text(encoding='utf-8-sig'))
        if data.get('type') == 'FeatureCollection':
            geometry = mapping(unary_union([shape(f['geometry']) for f in data['features']]))
        elif data.get('type') == 'Feature': geometry = data['geometry']
        else: geometry = data
        crs = data.get('crs', {}).get('properties', {}).get('name', 'EPSG:4326')
        return area_from_geometry(geometry, crs)
    if path.suffix.lower()=='.shp':
        present={p.name.lower() for p in path.parent.iterdir()}
        missing=[ext for ext in ('.shp','.shx','.dbf','.prj') if (path.stem+ext).lower() not in present]
        if missing:raise ValueError('Shapefile needs its companion files in the same folder. Missing: '+', '.join(missing))
    import geopandas as gpd
    src=gpd.read_file(path,engine='pyogrio')
    if not src.crs:
        raise ValueError('File has no CRS. Supply a correctly tagged vector file.')
    geometries=[g for g in src.geometry if g is not None and not g.is_empty]
    if not geometries:raise ValueError('The vector file contains no polygon geometry')
    if any(g.geom_type not in ('Polygon','MultiPolygon') for g in geometries):raise ValueError('Study/OSW boundary must contain polygons only')
    if any(not g.is_valid for g in geometries):raise ValueError('The vector file contains an invalid polygon; repair it before import')
    geometry=mapping(unary_union(geometries))
    return area_from_geometry(geometry,src.crs)

def point_xy(lon, lat, epsg, source_crs=4326):
    return Transformer.from_crs(source_crs, epsg, always_xy=True).transform(lon, lat)
