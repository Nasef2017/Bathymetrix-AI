"""Explicit separate-band monthly composite intake; no source modifications."""
import calendar,hashlib,json,math,re
from pathlib import Path
from contextlib import ExitStack
import numpy as np
import rasterio
from rasterio.vrt import WarpedVRT
from rasterio.enums import Resampling
from rasterio.transform import from_origin
from rasterio.features import geometry_mask
from rasterio.windows import Window,transform as window_transform
from .providers import file_hash,json_atomic
from .progress import report
from .engine import workflow
from .sensors import sensor_schema

def guess_band(path,sensor):
    name=Path(path).stem.upper();schema=sensor_schema(sensor)
    if 'QA_PIXEL' in name:return 'QA_PIXEL'
    if re.search(r'(^|[_-])SCL($|[_-])',name):return 'SCL'
    if schema.name=='Landsat':
        match=re.search(r'(?:SR_)?B0?([1-7])(?:$|[_-])',name)
        return 'SR_B'+match[1] if match else ''
    match=re.search(r'(?:^|[_-])(B(?:0?[1-9]|1[12]|8A))(?:$|[_-])',name)
    if not match:return ''
    value=match[1]
    return value if value=='B8A' else 'B'+value[1:].zfill(2)

def import_month(paths,*,sensor,year,month,encoding,area,output,log=lambda m:None,cancelled=lambda:False):
    schema=sensor_schema(sensor)
    if not 1<=month<=12 or not 2018<=year:raise ValueError('Specify the composite month/year')
    if encoding not in ('physical','source_dn'):raise ValueError('Declare reflectance encoding')
    if not set(schema.bands)<=set(paths):raise ValueError('Missing spectral bands: '+', '.join(set(schema.bands)-set(paths)))
    allowed=set(schema.bands)|{'SCL' if schema.name=='Sentinel-2' else 'QA_PIXEL'}
    if not set(paths)<=allowed:raise ValueError('Unexpected sensor band/quality mapping')
    source={};hashes={}
    for key,value in paths.items():
        spec=value if isinstance(value,dict) else {'path':value}
        path=str(Path(spec['path']).resolve())
        if path not in hashes:hashes[path]=file_hash(path)
        source[key]=dict(path=path,sha256=hashes[path],index=int(spec.get('index',1)),explicit_index='index' in spec)
    if len({(value['path'],value['index']) for value in source.values()})!=len(source):raise ValueError('A source channel cannot represent multiple spectral/quality bands')
    identity=hashlib.sha256(json.dumps(dict(source=source,sensor=schema.name,year=year,month=month,encoding=encoding,area=area.wgs84),sort_keys=True).encode()).hexdigest()
    folder=Path(output)/identity[:24];folder.mkdir(parents=True,exist_ok=True);receipt=folder/'import.json'
    if receipt.exists():
        saved=json.loads(receipt.read_text(encoding='utf-8'))
        if file_hash(saved['path'])==saved['sha256'] and all(file_hash(v['path'])==v['sha256'] for v in [*saved['spectral']['bands'].values(),*saved['spectral'].get('quality',{}).values()]):return saved
    from shapely.geometry import shape
    west,south,east,north=shape(area.utm).bounds;res=schema.resolution
    west=math.floor(west/res)*res;north=math.ceil(north/res)*res
    width,height=math.ceil((east-west)/res),math.ceil((north-south)/res)
    if width*height>100_000_000:raise ValueError('Study grid exceeds100million pixels')
    affine=from_origin(west,north,res,res)
    base=dict(driver='GTiff',count=1,width=width,height=height,crs=area.epsg,transform=affine,tiled=True,blockxsize=256,blockysize=256,compress='deflate',BIGTIFF='IF_SAFER')
    partial=folder/'completed-bands.json'
    completed=json.loads(partial.read_text(encoding='utf-8')) if partial.exists() else {}
    bands={};quality={};window_count=((width+255)//256)*((height+255)//256)
    for number,(key,item) in enumerate(source.items()):
        if cancelled():raise InterruptedError('Composite import paused/cancelled')
        is_qa=key in ('SCL','QA_PIXEL');path=folder/(key+'.tif');temp=path.with_suffix('.part.tif')
        cached=completed.get(key)
        if cached and Path(cached['path']).is_file() and file_hash(cached['path'])==cached['sha256']:
            (quality if is_qa else bands)[key]=cached;continue
        with rasterio.open(item['path']) as src:
            index=item['index']
            if not src.crs or not 1<=index<=src.count:raise ValueError('Invalid source channel/CRS for '+key)
            if src.count>1 and not item['explicit_index']:raise ValueError('Explicit channel-to-band mapping is required for multi-band TIFF: '+key)
            scale,offset=1.,0.
            if not is_qa:
                if encoding=='physical':
                    if src.scales[index-1]!=1 or src.offsets[index-1]!=0:raise ValueError('Physical SR input still declares a scale/offset: '+key)
                elif src.scales[index-1]!=1 or src.offsets[index-1]!=0:scale,offset=src.scales[index-1],src.offsets[index-1]
                elif schema.name=='Landsat':scale,offset=.0000275,-.2
                else:raise ValueError('Sentinel DN input needs documented raster scale/offset; supply decoded SR or metadata')
            dtype='uint16' if is_qa else 'float32';nodata=65535 if is_qa else np.nan
            with WarpedVRT(src,crs=area.epsg,transform=affine,width=width,height=height,resampling=Resampling.nearest,dtype='float32',nodata=np.nan) as view,rasterio.open(temp,'w',dtype=dtype,nodata=nodata,**base) as dst:
                done=0
                for row in range(0,height,256):
                    for col in range(0,width,256):
                        if cancelled():raise InterruptedError('Composite import paused/cancelled')
                        window=Window(col,row,min(256,width-col),min(256,height-row))
                        inside=geometry_mask([area.utm],(int(window.height),int(window.width)),window_transform(window,affine),invert=True)
                        values=view.read(index,window=window,masked=True).filled(np.nan);valid=inside&np.isfinite(values)
                        if encoding=='source_dn' and not is_qa:valid&=values!=0
                        if is_qa:
                            if np.any(values[valid]!=np.floor(values[valid])):raise ValueError('Quality values must be categorical integers')
                            out=np.full(values.shape,65535,dtype='uint16');out[valid]=values[valid].astype('uint16')
                        else:out=np.where(valid,values*scale+offset,np.nan).astype('float32')
                        dst.write(out,1,window=window);done+=1
                        report(log,number+done/window_count,len(source),'Adding monthly composite bands')
                dst.set_band_description(1,key)
                dst.update_tags(BATHYMETRIX_QUANTITY='qa_codes' if is_qa else 'surface_reflectance',BATHYMETRIX_REPRESENTATION='categorical' if is_qa else 'physical',SOURCE_PATH=item['path'],SOURCE_CHANNEL=str(index),SOURCE_SHA256=item['sha256'],scale_applied=str(scale),offset_applied=str(offset))
        temp.replace(path);spec=dict(path=str(path),index=1,sha256=file_hash(path),resolution=[res,res])
        (quality if is_qa else bands)[key]=spec;completed[key]=spec;json_atomic(partial,completed)
    rgb=folder/'monthly-rgb.tif';temp=rgb.with_suffix('.part.tif');profile={**base,'count':3,'dtype':'float32','nodata':np.nan}
    valid_count=total_count=0
    with ExitStack() as stack:
        readers=[stack.enter_context(rasterio.open(bands[schema.roles[role]]['path'])) for role in ('red','green','blue')]
        dst=stack.enter_context(rasterio.open(temp,'w',**profile))
        for _,window in readers[0].block_windows(1):
            if cancelled():raise InterruptedError('Composite RGB assembly paused/cancelled')
            values=np.stack([src.read(1,window=window,masked=True).filled(np.nan) for src in readers]);valid=np.isfinite(values).all(axis=0);values[:,~valid]=np.nan;dst.write(values,window=window)
            inside=geometry_mask([area.utm],valid.shape,window_transform(window,affine),invert=True);valid_count+=int(valid.sum());total_count+=int(inside.sum())
    temp.replace(rgb)
    result=dict(path=str(rgb),sha256=file_hash(rgb),month=month,year=year,sensor=schema.name,use=True,source_count='Unknown',lineage=[],imported_composite=True,
        settings=dict(roi=area.wgs84,epsg=area.epsg,resolution_m=res,scl_enabled=False,scl_excluded=[],aggregation='User-supplied monthly composite;not recomputed',sensor=schema.name),
        spectral=dict(identity=identity,bands=bands,observations=[],quality=quality,month=month,sensor=schema.name,imported=True,qa_aggregation='User supplied categorical quality only;no numeric median'),
        roi_pixels=total_count,valid_pixels=valid_count,valid_coverage_percent=100*valid_count/total_count if total_count else 0,
        warning='User-supplied composite. Source scene counts/dates/cloud and prior processing are unknown unless supplied. Added bands were aligned/clipped,not recomposited.')
    if valid_count==0:raise ValueError('Imported RGB has no valid pixels inside study area')
    json_atomic(receipt,result);log('Added '+calendar.month_name[month]+' '+str(year)+' composite;no Median recomputation.');return result
