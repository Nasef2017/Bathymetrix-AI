"""Read only the remote COG window needed for an in-memory map preview."""
import math
import numpy as np
import rasterio
from rasterio.vrt import WarpedVRT
from rasterio.enums import Resampling
from rasterio.features import geometry_mask
from rasterio.transform import from_bounds
from pyproj import Transformer
from shapely.geometry import shape,mapping,box
from shapely.ops import transform
from .providers import session,sign_asset,USER_AGENT
from .coverage import footprint_coverage,qualifies
from .progress import report
from ...qgis_interface.studio.rgb_display import common_limits,rgba as display_rgba

def render_scene(item,area,viewport,size,log=lambda x:None,cancelled=lambda:False,scl_mask=False,local_sources=None):
    report(log,0,4,"RGB preview: preparing source bands")
    projector=Transformer.from_crs(4326,3857,always_xy=True).transform
    footprint=footprint_coverage(area.wgs84,item.get('geometry'))
    if not qualifies(footprint):return {'empty':True,'coverage_rejected':True,'id':item['id'],'footprint_roi_percent':footprint}
    whole_roi=transform(projector,shape(area.wgs84))
    full_view=box(*viewport).covers(whole_roi)
    roi=whole_roi.intersection(box(*viewport))
    if roi.is_empty:return {"empty":True,"id":item["id"]}
    west,south,east,north=roi.bounds
    if east<=west or north<=south:return {"empty":True,"id":item["id"]}
    longest=min(1200,max(128,max(size)));ratio=min(longest/(east-west),longest/(north-south))
    width=max(1,math.ceil((east-west)*ratio));height=max(1,math.ceil((north-south)*ratio))
    affine=from_bounds(west,south,east,north,width,height)
    assets=item["assets"];keys=["B04","B03","B02"] if "B04" in assets else (["SR_B4","SR_B3","SR_B2"] if "SR_B4" in assets else ["red","green","blue"])
    if not all(k in assets for k in keys):raise ValueError("Scene has no complete RGB band set")
    http=None if local_sources else session();bands=[];resolutions=[]
    def source_path(key):
        if local_sources is not None:return local_sources[key]["path"]
        return sign_asset(assets[key]["href"],http)
    log("Loading Scene RGB: "+item["id"])
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",CPL_VSIL_CURL_USE_HEAD="YES",GDAL_HTTP_TIMEOUT="30",
                      GDAL_HTTP_CONNECTTIMEOUT="10",GDAL_HTTP_MAX_RETRY="1",GDAL_HTTP_RETRY_DELAY="1",
                      GDAL_HTTP_USERAGENT=USER_AGENT,GDAL_CACHEMAX=32*1024*1024,VSI_CACHE=False):
        for band_index,key in enumerate(keys):
            if cancelled():raise InterruptedError("Preview superseded")
            signed=source_path(key)
            if local_sources is None and not signed.startswith("https://"):raise ValueError("Remote preview requires an HTTPS COG asset")
            with rasterio.open(signed) as src:
                if not src.crs:raise ValueError("Preview source has no CRS")
                resolutions.append({"band":key,"native_resolution":list(src.res),"source_crs":str(src.crs)})
                with WarpedVRT(src,crs=3857,transform=affine,width=width,height=height,resampling=Resampling.nearest) as vrt:
                    bands.append(vrt.read(1,masked=True))
            report(log,band_index+1,4,f"RGB preview: {band_index+1}/3 bands read")
        scl=None;scl_info=None
        if scl_mask:
            key=next((k for k in ('SCL','scl') if k in assets),None)
            if not key:raise ValueError('SCL mask requested but this scene has no SCL asset')
            if cancelled():raise InterruptedError('Preview superseded')
            with rasterio.open(source_path(key)) as src:
                scl_info={'band':key,'native_resolution':list(src.res),'source_crs':str(src.crs)}
                with WarpedVRT(src,crs=3857,transform=affine,width=width,height=height,resampling=Resampling.nearest,dtype='float32',nodata=np.nan) as vrt:scl=vrt.read(1,masked=True).filled(np.nan)
    if cancelled():raise InterruptedError("Preview superseded")
    inside=geometry_mask([mapping(roi)],(height,width),affine,invert=True)
    valid=inside.copy();rgba=np.zeros((height,width,4),dtype="uint8")
    for data in bands:valid &= ~np.ma.getmaskarray(data) & np.isfinite(data.data)
    valid &= geometry_mask([mapping(transform(projector,shape(item['geometry'])))],(height,width),affine,invert=True)
    sampled_percent=100*int(valid.sum())/int(inside.sum()) if inside.any() else 0.
    if full_view and not qualifies(sampled_percent):
        return {'empty':True,'coverage_rejected':True,'id':item['id'],'preview_valid_percent':sampled_percent,
                'footprint_roi_percent':footprint,'coverage_method':'Sampled RGB validity over full ROI at display-grid resolution'}
    if scl_mask:
        from .composites import EXCLUDE
        valid &= np.isfinite(scl) & ~np.isin(scl,EXCLUDE) & (scl<=11)
    data=np.stack([band.astype('float32').filled(np.nan) for band in bands])
    limits=common_limits(data,valid)
    rgba=display_rgba(data,limits,valid)
    return {"id":item["id"],"rgba":rgba.tobytes(),"width":width,"height":height,"bounds":[west,south,east,north],
            "empty":False,"footprint_roi_percent":footprint,"preview_valid_percent":sampled_percent if full_view else None,"coverage_method":"ROI footprint (geodesic); RGB validity sampled on display grid when full ROI is visible","source":item.get("_provider"),"acquired":item.get("properties",{}).get("datetime"),
            "source_bands":resolutions,"scl_mask_enabled":bool(scl_mask),"scl_source":scl_info,"display_valid_percent":100*int(valid.sum())/int(inside.sum()) if inside.any() else 0.,"display_resolution_m":[(east-west)/width,(north-south)/height],
            "local_inputs":local_sources is not None,"display_stretch":("Local physical SR" if local_sources else "Source DN")+", common RGB 2–98 percentile; same transform for all channels; display only",
            "display_limits":limits,
            "original_downloaded":False}
