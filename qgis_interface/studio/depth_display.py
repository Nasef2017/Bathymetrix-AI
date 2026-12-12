"""Local SDB preview;linear exact min/max,transparent NoData,no value edits."""
from pathlib import Path
import math
import numpy as np
import rasterio
from rasterio.vrt import WarpedVRT
from rasterio.enums import Resampling
from rasterio.transform import from_bounds
from pyproj import Transformer
from shapely.geometry import shape
from shapely.ops import transform


def render_depth(path,area,*,cancelled=lambda:False):
    path=Path(path)
    low,high=float("inf"),float("-inf")
    with rasterio.open(path) as src:
        for _,window in src.block_windows(1):
            if cancelled():raise InterruptedError("SDB preview cancelled")
            a=src.read(1,window=window,masked=True).astype(np.float32).filled(np.nan)
            finite=a[np.isfinite(a)]
            if len(finite):low=min(low,float(finite.min()));high=max(high,float(finite.max()))
        if not np.isfinite([low,high]).all():raise ValueError("No valid SDB pixels")
        tags=src.tags();geometry=transform(Transformer.from_crs(4326,3857,always_xy=True).transform,shape(area.wgs84))
        west,south,east,north=geometry.bounds
        ratio=1400/max(east-west,north-south);width=max(1,math.ceil((east-west)*ratio));height=max(1,math.ceil((north-south)*ratio))
        affine=from_bounds(west,south,east,north,width,height)
        with WarpedVRT(src,crs=3857,transform=affine,width=width,height=height,
                      resampling=Resampling.nearest,dtype="float32",nodata=np.nan) as view:
            a=view.read(1,masked=True).filled(np.nan)
    finite=np.isfinite(a);fraction=np.zeros_like(a)
    if high>low:fraction[finite]=np.clip((a[finite]-low)/(high-low),0,1)
    if tags.get("target_quantity")=="depth_below_reference_m":fraction[finite]=1-fraction[finite]
    palette=np.asarray([[8,48,107],[8,81,156],[33,113,181],[65,182,196],[127,205,187],[199,233,180],[255,255,204]],dtype=float)
    stops=np.linspace(0,1,len(palette));rgba=np.zeros((height,width,4),dtype=np.uint8)
    for channel in range(3):rgba[:,:,channel]=np.interp(fraction,stops,palette[:,channel]).astype(np.uint8)
    if tags.get('display_kind')=='correction_m':
        bound=max(abs(low),abs(high));fraction[finite]=.5 if bound==0 else (a[finite]/bound+1)/2
        signed=np.asarray([[215,48,39],[255,255,255],[33,102,172]],dtype=float)
        for channel in range(3):rgba[:,:,channel]=np.interp(fraction,[0,.5,1],signed[:,channel]).astype(np.uint8)
    rgba[:,:,3]=finite.astype(np.uint8)*210
    if tags.get('display_kind')=='interpolated_pixels':
        rgba[:,:,:3]=[205,68,210];rgba[:,:,3]=(finite&(a>0)).astype(np.uint8)*230
    return {"rgba":rgba.tobytes(),"width":width,"height":height,"bounds":[west,south,east,north],
            "minimum":low,"maximum":high,"tags":tags,"path":str(path)}
