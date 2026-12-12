"""Local-only monthly spectral SR completion. QA codes never get numeric Medians."""
import hashlib,json,math,warnings
from contextlib import ExitStack
from pathlib import Path
import numpy as np
import rasterio
from rasterio.vrt import WarpedVRT
from rasterio.enums import Resampling
from rasterio.transform import from_origin
from rasterio.windows import Window,transform as window_transform
from rasterio.features import geometry_mask
from shapely.geometry import shape
from .composites import scene_path,EXCLUDE
from .sr_fallback import delivery_item
from .providers import file_hash,json_atomic
from .radiometry import spectral,ALIASES
from .progress import report,SliceLog


def canonical(key,sensor="Sentinel-2"):
    if sensor=="Landsat":
        aliases={"coastal":"SR_B1","blue":"SR_B2","green":"SR_B3","red":"SR_B4","nir08":"SR_B5","swir16":"SR_B6","swir22":"SR_B7"}
        return key.upper() if key.upper().startswith("SR_B") else aliases.get(key.lower(),key)
    return key.upper() if key.upper().startswith('B') and key[1:].replace('A','').isdigit() else ALIASES.get(key.lower(),key.lower())


def sources_for(record,items,root):
    lookup={i['id']:delivery_item(root,i) for i in items}
    observations=[]
    for receipt in record.get('lineage',[]):
        item=lookup.get(receipt['id'])
        if item is None:raise ValueError('Saved monthly source scene metadata is missing. Reopen the original project.')
        if item.get('_month')!=record['month']:raise ValueError('Saved monthly source group changed.')
        for value in receipt['assets'].values():
            if not Path(value['path']).is_file() or file_hash(value['path'])!=value['sha256']:raise ValueError('Saved monthly source band changed or is missing.')
        bands={}
        for key in item['assets']:
            if not spectral(item,key):continue
            role=canonical(key,"Landsat" if item.get("collection")=="landsat-c2-l2" else "Sentinel-2")
            if role in bands:continue
            path=scene_path(root,item,key)
            if not path.is_file():raise ValueError('Missing locally downloaded spectral band: '+key+'. Download it explicitly in step 3.')
            with rasterio.open(path) as src:
                tags=src.tags()
                if not src.crs or tags.get('BATHYMETRIX_QUANTITY',tags.get('DEPTHORBIT_QUANTITY'))!='surface_reflectance' or tags.get('BATHYMETRIX_REPRESENTATION',tags.get('DEPTHORBIT_REPRESENTATION'))!='physical' or src.scales[0]!=1 or src.offsets[0]!=0:
                    raise ValueError('OSW needs the decoded physical SR ROI exports. Rebuild the inputs in step 3.')
                if not src.crs.is_projected or src.crs.linear_units_factor[1]!=1:raise ValueError('Source spectral grid must declare projected metre units before preparation.')
                bands[role]={'path':str(path),'index':1,'sha256':file_hash(path),'resolution':list(src.res)}
        scl=None
        if record['settings'].get('scl_enabled',bool(record['settings'].get('scl_excluded'))):
            key='SCL' if 'SCL' in item['assets'] else 'scl';path=scene_path(root,item,key)
            if not path.is_file():raise ValueError('The saved SCL mode needs its locally cached quality band.')
            scl={'path':str(path),'index':1,'sha256':file_hash(path)}
        observations.append({'id':item['id'],'bands':bands,'scl':scl})
    if not observations:raise ValueError('No exact monthly source lineage. Registering a generic image does not supply band identities.')
    keys=set(observations[0]['bands'])
    if not ({'B02','B03','B04'}<=keys or {'SR_B2','SR_B3','SR_B4'}<=keys) or any(set(o['bands'])!=keys for o in observations):raise ValueError('Monthly source spectral band sets differ or RGB identities are unavailable.')
    return observations


def complete_month(record,items,area,root,output_root,log=lambda m:None,cancelled=lambda:False):
    if file_hash(record['path'])!=record['sha256']:raise ValueError('Saved RGB Median changed; review it again.')
    existing=record.get('spectral')
    if existing and all(Path(v['path']).is_file() and file_hash(v['path'])==v['sha256'] for v in existing['bands'].values()):
        for observation in existing.get('observations',[]):
            for spec in [*observation['bands'].values(),*([observation['scl']] if observation.get('scl') else [])]:
                if file_hash(spec['path'])!=spec['sha256']:raise ValueError('Cached observation changed')
        return record
    if record.get('imported_composite'):raise ValueError('Imported composite band changed;Add it again')
    observations=sources_for(record,items,root)
    identity=hashlib.sha256(json.dumps({'version':1,'rgb':record['sha256'],'sources':observations,'settings':record['settings']},sort_keys=True).encode()).hexdigest()
    folder=Path(output_root)/identity[:24];manifest=folder/'spectral.json'
    if manifest.exists():
        receipt=json.loads(manifest.read_text(encoding='utf-8'))
        if receipt.get('identity')==identity and all(Path(v['path']).is_file() and file_hash(v['path'])==v['sha256'] for v in receipt['bands'].values()):
            report(log,1,1,'Verified monthly spectral cache');log('Verified all-band monthly Median cache.');return dict(record,spectral=receipt)
    folder.mkdir(parents=True,exist_ok=True)
    rgb_ids=('SR_B4','SR_B3','SR_B2') if 'SR_B1' in observations[0]['bands'] else ('B04','B03','B02')
    resolution=record['settings'].get('resolution_m',10)
    bands={key:{'path':record['path'],'index':idx,'sha256':record['sha256'],'resolution':[resolution,resolution]} for idx,key in enumerate(rgb_ids,1)}
    partial=folder/'completed-bands.json'
    completed=json.loads(partial.read_text(encoding='utf-8')) if partial.exists() else {}
    keys=sorted(set(observations[0]['bands'])-set(bands))
    for band_index,key in enumerate(keys):
        if cancelled():raise InterruptedError('Spectral Median preparation cancelled')
        cached=completed.get(key)
        if cached and Path(cached['path']).is_file() and file_hash(cached['path'])==cached['sha256']:
            bands[key]=cached;report(log,band_index+1,max(1,len(keys)),'Verified spectral band checkpoint');continue
        resolutions=[o['bands'][key]['resolution'] for o in observations]
        if any(r!=resolutions[0] for r in resolutions):raise ValueError('Source native resolutions differ for '+key)
        rx,ry=resolutions[0];west,south,east,north=shape(area.utm).bounds
        west=math.floor(west/rx)*rx;north=math.ceil(north/ry)*ry
        width=math.ceil((east-west)/rx);height=math.ceil((north-south)/ry);affine=from_origin(west,north,rx,ry)
        if width*height>100_000_000:raise ValueError('Monthly spectral grid is too large; refine the study area.')
        final=folder/(key+'.tif');temporary=folder/(key+'.tif.part')
        log('Computing local monthly Median: '+key)
        with ExitStack() as stack:
            stack.enter_context(rasterio.Env(GDAL_CACHEMAX=64*1024*1024))
            views=[]
            for observation in observations:
                src=stack.enter_context(rasterio.open(observation['bands'][key]['path']))
                view=stack.enter_context(WarpedVRT(src,crs=area.epsg,transform=affine,width=width,height=height,resampling=Resampling.nearest,dtype='float32',nodata=np.nan))
                quality=None
                if observation['scl']:
                    q=stack.enter_context(rasterio.open(observation['scl']['path']))
                    quality=stack.enter_context(WarpedVRT(q,crs=area.epsg,transform=affine,width=width,height=height,resampling=Resampling.nearest,dtype='float32',nodata=np.nan))
                views.append((view,quality))
            dst=stack.enter_context(rasterio.open(temporary,'w',driver='GTiff',width=width,height=height,count=1,dtype='float32',crs=area.epsg,transform=affine,nodata=np.nan,compress='deflate',tiled=True,blockxsize=256,blockysize=256))
            block=max(16,min(256,int(math.sqrt(64*1024*1024/(len(views)*4*4)))//16*16))
            for row in range(0,height,block):
                for col in range(0,width,block):
                    if cancelled():raise InterruptedError('Spectral Median preparation cancelled')
                    window=Window(col,row,min(block,width-col),min(block,height-row));inside=geometry_mask([area.utm],(int(window.height),int(window.width)),window_transform(window,affine),invert=True);arrays=[]
                    for view,quality in views:
                        data=view.read(1,window=window,masked=True).filled(np.nan);valid=inside & np.isfinite(data)
                        if quality is not None:
                            q=quality.read(1,window=window,masked=True).filled(np.nan);valid &= np.isfinite(q) & ~np.isin(q,EXCLUDE) & (q<=11)
                        arrays.append(np.where(valid,data,np.nan))
                    with warnings.catch_warnings():
                        warnings.simplefilter('ignore',RuntimeWarning);values=np.nanmedian(np.stack(arrays),axis=0).astype('float32')
                    dst.write(values,1,window=window)
                report(log,band_index+min(row+block,height)/height,max(1,len(keys)),'Monthly spectral Medians')
            dst.set_band_description(1,key+' surface reflectance');dst.update_tags(BATHYMETRIX_QUANTITY='surface_reflectance',BATHYMETRIX_REPRESENTATION='physical')
        temporary.replace(final);bands[key]={'path':str(final),'index':1,'sha256':file_hash(final),'resolution':[rx,ry]};completed[key]=bands[key];json_atomic(partial,completed)
    receipt={'identity':identity,'bands':bands,'observations':observations,'scl_enabled':bool(record['settings'].get('scl_enabled')),'month':record['month'],'qa_aggregation':'not aggregated; source QA retained','rgb_validity':'existing joint-valid RGB Median retained','other_spectral_validity':'per-band finite source values, existing ROI/NoData and saved SCL exclusions','resampling':'nearest; native band resolution in project UTM'}
    json_atomic(manifest,receipt);log('All spectral monthly Medians ready. Quality codes remain unchanged.');return dict(record,spectral=receipt)


def complete_months(records,items,area,root,output_root,log=lambda m:None,cancelled=lambda:False):
    records=list(records);result=[]
    for index,record in enumerate(records):
        result.append(complete_month(record,items,area,root,output_root,SliceLog(log,100*index/len(records),100*(index+1)/len(records)),cancelled))
    return result
