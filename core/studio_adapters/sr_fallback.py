"""Same-observation Sentinel-2 SR failover; complete alternate delivery before publication."""
import copy,json,re,datetime as dt
from pathlib import Path
from urllib.parse import urlparse
import requests,rasterio
from shapely.geometry import shape
from . import providers
from .coverage import footprint_coverage,qualifies
from .roi_acquisition import download_roi,deduplicate,safe,digest,cancelled_check,retry
from .progress import SliceLog

PRODUCT=re.compile(r'(S2[ABC])_MSIL2A_(\d{8}T\d{6})_N(\d{4})_R(\d{3})_T(\d{2}[A-Z]{3})_(\d{8}T\d{6})(?:\.SAFE)?$')
ALIASES={'coastal':'B01','blue':'B02','green':'B03','red':'B04','rededge1':'B05','rededge2':'B06','rededge3':'B07','nir':'B08','nir08':'B8A','nir09':'B09','swir16':'B11','swir22':'B12','aot':'AOT','wvp':'WVP','scl':'SCL'}

def clean(item):
    result=copy.deepcopy(item)
    for asset in result.get('assets',{}).values():
        if 'href' in asset:asset['href']=providers.public_href(asset['href'])
    return result

def identity(item):
    product=str(item.get('properties',{}).get('s2:product_uri','')).rsplit('/',1)[-1]
    match=PRODUCT.fullmatch(product)
    if not match:raise ValueError('Same-time SR fallback needs a complete Sentinel-2 L2A product identifier; no date-only replacement is allowed.')
    satellite,sensing,baseline,orbit,tile,generation=match.groups()
    return {'satellite':satellite,'sensing':sensing,'tile':tile,'orbit':orbit,'baseline':baseline,'generation':generation,'product':product.removesuffix('.SAFE')}

def same_observation(a,b):
    try:x,y=identity(a),identity(b)
    except ValueError:return False
    return all(x[k]==y[k] for k in ('satellite','sensing','tile','orbit'))

def canonical(key,asset):
    name=next((str(b.get('name','')).upper() for b in asset.get('eo:bands',[]) if re.fullmatch(r'B(?:0[1-9]|1[12]|8A)',str(b.get('name','')).upper())),None)
    return name or ALIASES.get(key.lower(),key.replace('_','-'))

def mirror(selected,candidate):
    if not same_observation(selected,candidate):raise ValueError('Element84 candidate is not the same Sentinel-2 observation/tile.')
    if candidate.get('collection') not in ('sentinel-2-l2a','sentinel-2-c1-l2a'):raise ValueError('Element84 fallback must be L2A Surface Reflectance.')
    result=clean(candidate);assets={}
    for key,asset in providers.band_assets(candidate,'ALL'):
        name=canonical(key,asset)
        if name in assets:raise ValueError('Duplicate fallback band alias: '+name)
        assets[name]=copy.deepcopy(asset);assets[name]['href']=providers.public_href(asset['href'])
    if not all(b in assets for b in ('B02','B03','B04','SCL')):raise ValueError('Fallback lacks the complete Sentinel-2 SR/quality band set.')
    result.update(id=selected['id'],collection='sentinel-2-l2a',assets=assets,_provider='Element84',_month=selected.get('_month'))
    result['properties']['bathymetrix:delivery']={'provider':'Element84','item_id':candidate['id'],'collection':candidate['collection'],'product_uri':candidate['properties']['s2:product_uri'],'baseline':identity(candidate)['baseline'],'selected_id':selected['id'],'same_observation':identity(selected)['sensing'],'pixel_equality_claimed':False}
    return result

def find_match(selected,area,log,cancelled):
    original=identity(selected);time=dt.datetime.strptime(original['sensing'],'%Y%m%dT%H%M%S').replace(tzinfo=dt.timezone.utc)
    # Catalog datetime can be tile time rather than datatake start; match the product sensing timestamp exactly below.
    interval=(time-dt.timedelta(days=1)).isoformat().replace('+00:00','Z')+'/'+(time+dt.timedelta(days=1)).isoformat().replace('+00:00','Z')
    candidates=[];http=providers.session()
    for collection in ('sentinel-2-c1-l2a','sentinel-2-l2a'):
        cancelled_check(cancelled)
        body={'collections':[collection],'bbox':list(shape(area.wgs84).bounds),'datetime':interval,'limit':100}
        url=providers.CATALOGS['Element84']+'/search';method='POST';request_body=body;seen_pages=set();seen_items=set()
        while url:
            cancelled_check(cancelled)
            page_key=digest({'url':url,'method':method,'body':request_body})
            if page_key in seen_pages or len(seen_pages)>=50:raise ValueError('Fallback catalog pagination did not finish; no truncated match will be used.')
            seen_pages.add(page_key)
            response=http.post(url,json=request_body,timeout=(15,90)) if method=='POST' else http.get(url,timeout=(15,90))
            response.raise_for_status();payload=response.json();features=payload.get('features',[])
            for item in features:
                item.setdefault('collection',collection)
                if item['id'] in seen_items:continue
                seen_items.add(item['id'])
                if same_observation(selected,item) and qualifies(footprint_coverage(area.wgs84,item.get('geometry'))):candidates.append(item)
            if len(seen_items)>2000:raise ValueError('Too many fallback catalog matches; narrow the study area. No truncated list is accepted.')
            nxt=next((link for link in payload.get('links',[]) if link.get('rel')=='next'),None)
            if not features or not nxt:break
            url=nxt['href'];method=nxt.get('method','GET');request_body=nxt.get('body')
            if method=='POST' and nxt.get('merge'):request_body={**body,**(request_body or {})}
        if candidates:break
    if not candidates:raise ValueError('No Element84 SR scene matches the selected acquisition time, satellite, orbit and tile. Existing MPC patches retained.')
    candidate=max(candidates,key=lambda i:(identity(i)['product']==original['product'],identity(i)['baseline']==original['baseline'],identity(i)['baseline'],identity(i)['generation'],i['id']))
    log('Element84 matched sensing '+original['sensing']+' / '+original['satellite']+' / '+original['tile']+'; delivery '+candidate['id']+'; processing baseline '+original['baseline']+' -> '+identity(candidate)['baseline']+'. SR values may differ between processing versions.')
    return candidate

def transfer_failure(error):
    if isinstance(error,InterruptedError):return False
    if isinstance(error,requests.RequestException):return True
    if isinstance(error,rasterio.errors.RasterioIOError):return True
    return isinstance(error,RuntimeError) and str(error).startswith('COG window connection failed after retries.')

def download_with_fallback(items,area,root,log=lambda m:None,cancelled=lambda:False,originals=None,enabled=True):
    items=deduplicate(items,log);root=Path(root);files=[]
    for number,item in enumerate(items):
        cancelled_check(cancelled);stage=SliceLog(log,100*number/max(1,len(items)),100*(number+1)/max(1,len(items)))
        can_fallback=enabled and item.get('_provider')=='Microsoft Planetary Computer' and item.get('collection')=='sentinel-2-l2a'
        selection=digest(clean(item));index_path=root/'roi-index.json'
        try:main_index=json.loads(index_path.read_text(encoding='utf-8'))
        except FileNotFoundError:main_index=None
        if main_index is not None and digest(main_index.get('roi'))!=digest(area.wgs84):raise ValueError('ROI directory belongs to a different study polygon.')
        previous=(main_index or {}).get('scenes',{}).get(item['id'],{}).get('fallback')
        if can_fallback and previous and previous.get('selection_key')==selection:
            alternate=previous['delivery_item'];delivery_root=Path(previous['delivery_root']).resolve()
            if not delivery_root.is_relative_to(root.resolve()):raise ValueError('Fallback cache points outside the ROI directory.')
            stage('Reusing the recorded same-time Element84 delivery; source scene ID remains '+item['id'])
            files.extend(retry(lambda:download_roi([alternate],area,delivery_root,stage,cancelled),stage,cancelled));continue
        try:
            primary_files=download_roi([item],area,root,stage,cancelled,originals)
            if previous:
                primary_index=json.loads(index_path.read_text(encoding='utf-8'));record=primary_index['scenes'][item['id']];record.pop('fallback',None)
                primary_keys={k for k,a in providers.band_assets(item,'ALL') if Path(urlparse(a['href']).path).suffix.lower() in ('.tif','.tiff') or 'tiff' in a.get('type','').lower()}
                from .runtime_paths import scene_folder_name
                record['assets']={k:str(root/scene_folder_name(item)/(safe(k)+'.tif')) for k in primary_keys}
                providers.json_atomic(index_path,primary_index)
            files.extend(primary_files);continue
        except Exception as error:
            if not can_fallback or not transfer_failure(error) or cancelled():raise
            stage('MPC transfer failed after its retry policy. Searching Element84 for the same sensing time/tile; existing MPC files are preserved.')
        candidate=find_match(item,area,stage,cancelled);alternate=mirror(item,candidate)
        from .runtime_paths import scene_folder_name
        delivery_root=root/'fb'/scene_folder_name(item)/digest(clean(candidate))[:16]
        # Never overwrite completed MPC bands or publish a partially completed alternate scene.
        delivered=retry(lambda:download_roi([alternate],area,delivery_root,stage,cancelled),stage,cancelled)
        cancelled_check(cancelled)
        alt_index=json.loads((delivery_root/'roi-index.json').read_text(encoding='utf-8'))
        try:index=json.loads(index_path.read_text(encoding='utf-8'))
        except FileNotFoundError:index={'schema':1,'roi':area.wgs84,'scenes':{}}
        if digest(index.get('roi'))!=digest(area.wgs84):raise ValueError('Fallback index belongs to a different study polygon.')
        record=alt_index['scenes'][item['id']]
        record['fallback']={'selection_key':selection,'selected_id':item['id'],'delivery_id':candidate['id'],'provider':'Element84','delivery_root':str(delivery_root),'delivery_item':clean(alternate)}
        index['scenes'][item['id']]=record
        providers.json_atomic(delivery_root/'delivery-catalog-item.json',clean(candidate))
        providers.json_atomic(index_path,index)
        stage('Same-time Element84 SR delivery complete. Logical scene ID retained: '+item['id'])
        files.extend(delivered)
    return files

def delivery_item(root,item):
    index=Path(root)/'roi-index.json'
    if not index.exists():return item
    data=json.loads(index.read_text(encoding='utf-8'));fallback=data.get('scenes',{}).get(item['id'],{}).get('fallback')
    if not fallback:return item
    if fallback.get('selection_key')!=digest(clean(item)):raise ValueError('Fallback delivery no longer matches the selected source scene.')
    result=copy.deepcopy(fallback['delivery_item']);result['_month']=item.get('_month');return result
