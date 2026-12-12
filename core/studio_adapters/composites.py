from .progress import report,SliceLog
"""RGB review only. Not an approved SDB scientific-processing pipeline."""
import hashlib
import json
import math
import re
import warnings
from defusedxml import ElementTree as ET
from contextlib import ExitStack
from pathlib import Path
from urllib.parse import urlparse
import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.features import geometry_mask
from rasterio.transform import from_origin
from rasterio.vrt import WarpedVRT
from rasterio.windows import Window,transform as window_transform
from shapely.geometry import shape
from .providers import file_hash,json_atomic,public_href

EXCLUDE=[0,1,3,8,9,10,11]

def scene_path(root,item,key):
    index=Path(root)/'roi-index.json'
    if index.exists():
        data=json.loads(index.read_text(encoding='utf-8'));value=data.get('scenes',{}).get(item['id'],{}).get('assets',{}).get(key)
        if not value:raise ValueError('Missing clipped ROI asset: '+key)
        path=Path(value).resolve()
        if not path.is_relative_to(Path(root).resolve()):raise ValueError('ROI index points outside its dataset')
        return path
    suffix=Path(urlparse(public_href(item['assets'][key]['href'])).path).suffix or '.tif'
    from .runtime_paths import scene_folder_name
    compact=Path(root)/scene_folder_name(item)/(key+suffix)
    if compact.is_file():return compact
    return Path(root)/re.sub(r'[^a-zA-Z0-9_.-]','_',item['id'])/(key+suffix)

def calibration(item,key,originals):
    path=scene_path(originals,item,key) if item["assets"][key].get("href") else Path("__missing_reflectance_asset__")
    if path.exists():
        with rasterio.open(path) as src:
            tags=src.tags()
            if tags.get('BATHYMETRIX_REPRESENTATION',tags.get('DEPTHORBIT_REPRESENTATION'))=='physical' and tags.get('BATHYMETRIX_QUANTITY',tags.get('DEPTHORBIT_QUANTITY'))=='surface_reflectance':return 1.,0.,'ROI Float32 physical SR; already calibrated'

    bands=item['assets'][key].get('raster:bands',[])
    if bands and 'scale' in bands[0]:return float(bands[0]['scale']),float(bands[0].get('offset',0)),'STAC raster:bands'
    metadata=next((k for k in ('product-metadata','product_metadata') if k in item['assets']),None)
    if not metadata:raise ValueError('Missing source reflectance calibration metadata for '+item['id'])
    tree=ET.parse(scene_path(originals,item,metadata))
    tag=lambda e:e.tag.rsplit('}',1)[-1]
    quant=next((float(e.text) for e in tree.iter() if tag(e)=='BOA_QUANTIFICATION_VALUE'),None)
    if not quant or quant<=0:raise ValueError('Missing BOA quantification value; will not guess radiometry')
    band_id={'B02':'1','B03':'2','B04':'3','blue':'1','green':'2','red':'3'}[key]
    offset=next((float(e.text) for e in tree.iter() if tag(e)=='BOA_ADD_OFFSET' and e.attrib.get('band_id')==band_id),None)
    if offset is None:
        baseline=item.get('properties',{}).get('s2:processing_baseline')
        if baseline is None or float(baseline)>=4:raise ValueError('Missing required BOA offset in source metadata')
        offset=0
    return 1/quant,offset/quant,'SAFE product metadata'

def build_month(item_group,area,originals,derived,log=lambda x:None,cancelled=lambda:False,scl_mask=False):
    if not item_group:raise ValueError('A monthly Median needs source scenes')
    from .sr_fallback import delivery_item
    item_group=[delivery_item(originals,item) for item in item_group]
    month=item_group[0].get('_month')
    if any(i.get('_month')!=month for i in item_group):raise ValueError('Cannot mix different months into one monthly Median')
    landsat=all(i.get('collection')=='landsat-c2-l2' for i in item_group)
    if not landsat and any(i.get('collection')=='landsat-c2-l2' for i in item_group):raise ValueError('Mixed sensors in one monthly composite')
    if landsat and scl_mask:raise ValueError('SCL preview masking applies to Sentinel-2 only; use the separate QA_PIXEL Water workflow for Landsat')
    resolution=30 if landsat else 10
    settings={'roi':area.wgs84,'epsg':area.epsg,'resolution_m':resolution,'scl_enabled':bool(scl_mask),'scl_excluded':EXCLUDE if scl_mask else [],
              'rgb_resampling':'nearest','scl_resampling':'nearest' if scl_mask else 'not used','roi_pixel_rule':'center',
              'aggregation':'per-band nanmedian; all RGB bands must be valid per scene; each STAC item is one observation',
              'purpose':'RGB review only; not scientific SDB input'}
    lineage=[]
    for item in item_group:
        rgb=['SR_B4','SR_B3','SR_B2'] if landsat and 'SR_B4' in item['assets'] else (['B04','B03','B02'] if 'B04' in item['assets'] else ['red','green','blue'])
        scl='SCL' if 'SCL' in item['assets'] else 'scl'
        files={k:str(scene_path(originals,item,k)) for k in rgb+([scl] if scl_mask else [])}
        scales=[calibration(item,k,originals) for k in rgb]
        lineage.append({'id':item['id'],'provider':item['_provider'],'acquired':item.get('properties',{}).get('datetime'),
                        'scene_cloud_percent':item.get('properties',{}).get('eo:cloud_cover'),
                        'assets':{k:{'path':v,'source':public_href(item['assets'][k]['href']),'sha256':file_hash(v)} for k,v in files.items()},
                        'calibration':scales})
    cache_key=hashlib.sha256(json.dumps({'settings':settings,'lineage':lineage},sort_keys=True).encode()).hexdigest()[:20]
    output=Path(derived)/cache_key;output.mkdir(parents=True,exist_ok=True)
    final=output/f'median-rgb-{resolution}m.tif';manifest=output/'quality.json';count_path=output/'valid-observations.tif'
    if manifest.exists() and final.exists() and count_path.exists():
        saved=json.loads(manifest.read_text())
        if saved.get('sha256')==file_hash(final) and saved.get('counts_sha256')==file_hash(count_path):
            log('Verified monthly Median cache: '+str(month));return saved
    west,south,east,north=shape(area.utm).bounds
    west=math.floor(west/resolution)*resolution;north=math.ceil(north/resolution)*resolution
    width=math.ceil((east-west)/resolution);height=math.ceil((north-south)/resolution)
    if width*height>100_000_000:raise ValueError('ROI exceeds 100 million pixels. Refine it; resolution will not be reduced automatically.')
    transform=from_origin(west,north,resolution,resolution)
    profile={'driver':'GTiff','width':width,'height':height,'crs':area.epsg,'transform':transform,
             'tiled':True,'blockxsize':256,'blockysize':256,'compress':'deflate','BIGTIFF':'IF_SAFER'}
    temporary=final.with_suffix('.tif.part');count_tmp=count_path.with_suffix('.tif.part')
    valid_pixels=0;roi_pixels=0;total_observations=0
    log(f'Computing REAL masked monthly RGB Median: {len(item_group)} scenes, {width} × {height}, {resolution} m')
    with ExitStack() as stack:
        stack.enter_context(rasterio.Env(GDAL_CACHEMAX=64*1024*1024))
        sources=[]
        for item,record in zip(item_group,lineage):
            keys=list(record['assets']);views=[]
            for key in keys:
                src=stack.enter_context(rasterio.open(record['assets'][key]['path']))
                if not src.crs:raise ValueError('Source CRS missing: '+item['id'])
                if key not in ('SCL','scl') and (abs(src.res[0]-resolution)>.01 or abs(src.res[1]-resolution)>.01):raise ValueError('RGB input resolution does not match its sensor')
                view=stack.enter_context(WarpedVRT(src,crs=area.epsg,transform=transform,width=width,height=height,
                                                  resampling=Resampling.nearest,nodata=float("nan"),dtype="float32"))
                views.append(view)
            sources.append((views,record['calibration']))
        dst=stack.enter_context(rasterio.open(temporary,'w',count=3,dtype='float32',nodata=float('nan'),**profile))
        counts=stack.enter_context(rasterio.open(count_tmp,'w',count=1,dtype='uint16',nodata=0,**profile))
        block=max(16,min(256,int(math.sqrt(128*1024*1024/(len(item_group)*3*4*4)))//16*16))
        for row in range(0,height,block):
            for col in range(0,width,block):
                if cancelled():raise InterruptedError('Median calculation cancelled; no complete artifact published')
                window=Window(col,row,min(block,width-col),min(block,height-row))
                inside=geometry_mask([area.utm],(int(window.height),int(window.width)),window_transform(window,transform),invert=True)
                roi_pixels+=int(inside.sum());observations=[]
                for views,scales in sources:
                    rgb=np.stack([v.read(1,window=window,masked=True).filled(np.nan) for v in views[:3]])
                    valid=inside & np.all(np.isfinite(rgb),axis=0)
                    if scl_mask:
                        scl=views[3].read(1,window=window)
                        valid &= ~np.isin(scl,EXCLUDE) & (scl<=11)
                    values=np.stack([rgb[b].astype('float32')*scales[b][0]+scales[b][1] for b in range(3)])
                    values[:,~valid]=np.nan;observations.append(values)
                data=np.stack(observations);n=np.isfinite(data[:,0]).sum(axis=0).astype('uint16')
                with warnings.catch_warnings():
                    warnings.simplefilter('ignore',RuntimeWarning);median=np.nanmedian(data,axis=0).astype('float32')
                dst.write(median,window=window);counts.write(n,1,window=window)
                valid_pixels+=int(((n>0)&inside).sum());total_observations+=int(n.sum())
            report(log,min(row+block,height),height,'Monthly RGB Median: raster rows complete')
            log(f'Median progress: {min(row+block,height)}/{height} raster rows')
        dst.set_band_description(1,'Red surface reflectance');dst.set_band_description(2,'Green surface reflectance');dst.set_band_description(3,'Blue surface reflectance')
    temporary.replace(final);count_tmp.replace(count_path)
    result={'path':str(final),'counts_path':str(count_path),'month':month,'source_count':len(item_group),
            'lineage':lineage,'sensor':'Landsat' if landsat else 'Sentinel-2','settings':settings,'roi_pixels':roi_pixels,'valid_pixels':valid_pixels,
            'valid_coverage_percent':100*valid_pixels/roi_pixels if roi_pixels else 0,
            'mean_observations_per_roi_pixel':total_observations/roi_pixels if roi_pixels else 0,
            'sha256':file_hash(final),'counts_sha256':file_hash(count_path),'use':True,
            'warning':('SCL is On: native quality labels use nearest-neighbour expansion.' if scl_mask else 'SCL is Off: source NoData and polygon clipping still apply; clouds/shadows may remain.')+' Scene cloud metadata is not ROI cloud percentage. Visual quality is not depth accuracy.'}
    json_atomic(manifest,result);log(f'Median ready: {result["valid_coverage_percent"]:.1f}% valid ROI pixel coverage.');return result

def build_months(items,area,originals,derived,log=lambda x:None,cancelled=lambda:False,scl_mask=False):
    results=[]
    months=sorted(set(i['_month'] for i in items))
    for index,month in enumerate(months):
        results.append(build_month([i for i in items if i['_month']==month],area,originals,derived,SliceLog(log,100*index/len(months),100*(index+1)/len(months)),cancelled,scl_mask=scl_mask))
    return results
