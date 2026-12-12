"""Step5 adapter: cached spectral Medians -> independent OSW engine. No network."""
import hashlib,json,uuid
from pathlib import Path
import numpy as np
import rasterio
from rasterio.vrt import WarpedVRT
from rasterio.enums import Resampling
from rasterio.windows import Window
from pyproj import CRS,Transformer
from shapely.geometry import shape,mapping
from shapely.ops import transform
from ...core.studio_adapters.engine import workflow,METHODS
from ...core.studio_adapters.providers import json_atomic,file_hash
from ...core.studio_adapters.spectral_medians import complete_months
from ...core.studio_adapters.progress import SliceLog,report


def signature(records,area,deep_reference=None):
    return hashlib.sha256(json.dumps({**({'deep_reference':deep_reference} if deep_reference is not None else {}),'roi':area.wgs84 if area else None,'records':[(r.get('path'),r.get('sha256'),r.get('use',True),r.get('settings')) for r in records]},sort_keys=True).encode()).hexdigest()


def prepare(records,items,area,root,output,log=lambda m:None,cancelled=lambda:False,spectral_output=None):
    selected=[r for r in records if r.get('use',True)]
    if not selected:raise ValueError('Accept at least one monthly Median first.')
    completed=complete_months(selected,items,area,root,Path(spectral_output) if spectral_output else Path(output).parent/'spectral',log,cancelled)
    scenes=[]
    for record in completed:
        if cancelled():raise InterruptedError('OSW preparation cancelled')
        bands=record['spectral']['bands']
        nir_key='SR_B5' if 'SR_B5' in bands else 'B08'
        if nir_key not in bands:raise ValueError('OSW requires the sensor NIR band')
        with rasterio.open(record['path']) as rgb:
            grid={'crs_wkt':rgb.crs.to_wkt(),'transform':list(rgb.transform)[:6],'width':rgb.width,'height':rgb.height}
            profile=rgb.profile.copy();profile.update(count=1,dtype='float32',nodata=np.nan)
        path=Path(output)/'aligned'/(record['spectral']['identity'][:24]+'-'+uuid.uuid4().hex)/'nir.tif';path.parent.mkdir(parents=True,exist_ok=True)
        # Rebuild alignment into a fresh temporary file; original Medians are untouched.
        tmp=path.with_suffix('.part.tif')
        with rasterio.open(bands[nir_key]['path']) as src,rasterio.open(record['path']) as rgb:
            with WarpedVRT(src,crs=grid['crs_wkt'],transform=rgb.transform,width=rgb.width,height=rgb.height,resampling=Resampling.nearest,dtype='float32',nodata=np.nan) as vrt,rasterio.open(tmp,'w',**profile) as dst:
                for row in range(0,rgb.height,256):
                    if cancelled():raise InterruptedError('OSW preparation cancelled')
                    for col in range(0,rgb.width,256):
                        window=Window(col,row,min(256,rgb.width-col),min(256,rgb.height-row));data=vrt.read(bands[nir_key]['index'],window=window,masked=True).filled(np.nan);inside=~np.any(np.ma.getmaskarray(rgb.read([1,2,3],window=window,masked=True)),axis=0);data[~inside]=np.nan;dst.write(data,1,window=window)
                dst.update_tags(BATHYMETRIX_QUANTITY='surface_reflectance',BATHYMETRIX_REPRESENTATION='physical')
        tmp.replace(path)
        scenes.append({'id':str(record['month']),'quantity':'surface_reflectance','domain_mode':'valid_source','preview_path':record['path'],'bands':{'blue':{'path':record['path'],'index':3},'green':{'path':record['path'],'index':2},'red':{'path':record['path'],'index':1},'nir':{'path':str(path),'index':1}}})
    by_path={r['path']:r for r in completed}
    return [by_path.get(r['path'],r) for r in records],scenes


def generate(records,items,area,root,output,method,log=lambda m:None,cancelled=lambda:False,import_path=None,deep_reference=None,spectral_output=None):
    completed,scenes=prepare(records,items,area,root,output,SliceLog(log,0,65),cancelled,spectral_output=spectral_output)
    report(log,70,100,'Generating OSW polygons')
    if cancelled():raise InterruptedError('OSW preparation cancelled')
    if method == 'deep_reference' and not import_path:
        if deep_reference is None:raise ValueError('Draw a Deep / Dark reference polygon first.')
        from rasterio.features import geometry_mask
        folder=Path(output)/'references'/uuid.uuid4().hex;folder.mkdir(parents=True,exist_ok=True)
        json_atomic(folder/'drawn-reference.geojson',{'type':'FeatureCollection','crs':{'type':'name','properties':{'name':'EPSG:4326'}},'features':[{'type':'Feature','properties':{},'geometry':deep_reference}]})
        original=shape(deep_reference)
        for scene in scenes:
            if cancelled():raise InterruptedError('Reference preparation cancelled')
            with rasterio.open(scene['bands']['blue']['path']) as src:
                projected=transform(Transformer.from_crs(4326,src.crs,always_xy=True).transform,original)
                sample=geometry_mask([mapping(projected)],(src.height,src.width),src.transform,invert=True)
                profile=src.profile.copy();profile.update(count=1,dtype='uint8',nodata=None)
            path=folder/(scene['id']+'-reference.tif')
            with rasterio.open(path,'w',**profile) as dst:dst.write(sample.astype('uint8'),1)
            scene['deep_reference']={'path':str(path),'index':1}
    log('Importing existing OSW polygon.' if import_path else 'Generating an independent OSW candidate for each selected monthly Median.')
    run=workflow.import_polygon(import_path,scenes,Path(output)/'runs') if import_path else workflow.build_candidates(scenes,method,Path(output)/'runs',cancelled=cancelled)
    report(log,100,100,'OSW polygons ready for review')
    return {'records':completed,'state':{'run':str(run),'signature':signature(completed,area,deep_reference if method=='deep_reference' else None),'deep_reference':deep_reference if method=='deep_reference' else None,'accepted':False},'review':workflow.review(run)}


def polygon(path,target_crs=4326):
    data=json.loads(Path(path).read_text(encoding='utf-8'));crs=data.get('crs',{}).get('properties',{}).get('name')
    if not crs:raise ValueError('OSW polygon CRS is missing.')
    geometry=shape(data['features'][0]['geometry'])
    from ...core.studio_adapters.domain import _reproject_geom
    return mapping(_reproject_geom(geometry, crs, target_crs))


def review_records(state,records):
    payload=workflow.review(state['run']);selected=[r for r in records if r.get('use',True)];rows=[]
    if payload['state']=='accepted':
        for record in selected:rows.append({'id':payload['selected_id'],'record':record,'polygon_path':payload['polygon_path']})
    elif payload['method']=='existing_polygon':
        for record in selected:rows.append(dict(payload['candidates'][0],record=record))
    else:
        lookup={str(r['month']):r for r in selected}
        for candidate in payload['candidates']:
            if candidate['id'] not in lookup:raise ValueError('OSW review does not match selected monthly Medians.')
            rows.append(dict(candidate,record=lookup[candidate['id']]))
    return payload,rows


def accept_checked(state,candidate_id,records,area,cancelled=lambda:False):
    if state['signature']!=signature(records,area,state.get('deep_reference')):raise ValueError('Monthly review changed. Generate OSW again.')
    for record in records:
        if not record.get('use',True):continue
        if cancelled():raise InterruptedError('OSW acceptance cancelled')
        if file_hash(record['path'])!=record['sha256']:raise ValueError('RGB Median changed. Review the inputs again.')
        receipt=record.get('spectral')
        if not receipt:raise ValueError('Spectral Median receipt unavailable.')
        for spec in receipt['bands'].values():
            if file_hash(spec['path'])!=spec['sha256']:raise ValueError('Spectral Median changed. Prepare OSW again.')
        for observation in receipt['observations']:
            for spec in [*observation['bands'].values(),*([observation['scl']] if observation['scl'] else [])]:
                if file_hash(spec['path'])!=spec['sha256']:raise ValueError('Cached source band changed. Prepare OSW again.')
    return workflow.accept(state['run'],candidate_id,cancelled=cancelled)
