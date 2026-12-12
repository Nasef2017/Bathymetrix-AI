"""Local Median visualization only; raster values and quality records stay unchanged."""
import calendar,math
from functools import lru_cache
from pathlib import Path
import numpy as np
import rasterio
from rasterio.vrt import WarpedVRT
from rasterio.enums import Resampling
from rasterio.features import geometry_mask
from rasterio.transform import from_bounds
from pyproj import Transformer
from shapely.geometry import shape,mapping,box
from shapely.ops import transform
from ...core.studio_adapters.progress import report
from .rgb_display import common_limits,rgba

def title(record):
    month=record.get('month');name=calendar.month_name[month] if isinstance(month,int) and 1<=month<=12 else 'Unknown month'
    years=sorted({str(r.get('acquired',''))[:4] for r in record.get('lineage',[]) if str(r.get('acquired',''))[:4].isdigit()})
    if record.get('year') and not years:years=[str(record['year'])]
    return name+(' '+', '.join(years) if years else '')

@lru_cache(maxsize=16)
def stretch(path,mtime,size):
    with rasterio.open(path) as src:
        if src.count<3:raise ValueError('Monthly Median has fewer than three RGB bands')
        factor=min(1,512/max(src.width,src.height));data=src.read([1,2,3],out_shape=(3,max(1,round(src.height*factor)),max(1,round(src.width*factor))),masked=True,out_dtype="float32").filled(np.nan)
    return common_limits(data)


def thumbnail(record,maximum=420):
    path=Path(record['path']);stat=path.stat();limits=stretch(str(path),stat.st_mtime_ns,stat.st_size)
    with rasterio.open(path) as src:
        factor=min(1,maximum/max(src.width,src.height));data=src.read([1,2,3],out_shape=(3,max(1,round(src.height*factor)),max(1,round(src.width*factor))),masked=True,out_dtype="float32").filled(np.nan)
    return rgba(data,limits)

def render_median(record,area,viewport,size,log=lambda m:None,cancelled=lambda:False):
    path=Path(record['path']);stat=path.stat();limits=stretch(str(path),stat.st_mtime_ns,stat.st_size)
    if cancelled():raise InterruptedError('Preview superseded')
    geometry=transform(Transformer.from_crs(4326,3857,always_xy=True).transform,shape(area.wgs84)).intersection(box(*viewport))
    if geometry.is_empty:return {'empty':True,'id':title(record)}
    west,south,east,north=geometry.bounds;maximum=min(1600,max(128,max(size)));ratio=min(maximum/(east-west),maximum/(north-south));width=max(1,math.ceil((east-west)*ratio));height=max(1,math.ceil((north-south)*ratio));affine=from_bounds(west,south,east,north,width,height)
    report(log,0,3,'Reading local monthly Median');log('Loading local monthly Median: '+title(record))
    with rasterio.open(path) as src:
        if not src.crs:raise ValueError('Median CRS is missing')
        native_crs=str(src.crs);native_res=list(src.res)
        with WarpedVRT(src,crs=3857,transform=affine,width=width,height=height,resampling=Resampling.nearest,nodata=np.nan,dtype='float32') as vrt:
            data=vrt.read([1,2,3],masked=True,out_dtype="float32").filled(np.nan)
    if cancelled():raise InterruptedError('Preview superseded')
    report(log,2,3,'Masking Median display to study polygon');inside=geometry_mask([mapping(geometry)],(height,width),affine,invert=True);image=rgba(data,limits,inside)
    report(log,3,3,'Monthly Median display ready')
    return {'empty':False,'id':title(record),'source':'Local monthly RGB Median','acquired':title(record),'rgba':image.tobytes(),'width':width,'height':height,'bounds':[west,south,east,north],'path':str(path),'native_crs':native_crs,'native_resolution':native_res,'display_stretch':'Common RGB 2–98 percentile of a cached whole-Median display sample; same transform for all channels, unchanged during pan/zoom','display_limits':limits,'scientific_values_modified':False,'outside_polygon':'Transparent NoData'}
