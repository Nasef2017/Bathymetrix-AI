import calendar
import copy
import hashlib
import json
import os
import re
from pathlib import Path
from urllib.parse import urlparse, parse_qs, urlencode, urlunparse
import requests
from .asset_transport import sign_asset,http_asset_url
from .coverage import footprint_coverage,qualifies
from .progress import report
from .products import require_sr,product_label
from .runtime_paths import scene_folder_name

USER_AGENT = 'Bathymetrix-AI/9.0 (QGIS Studio)'
CATALOGS = {'Microsoft Planetary Computer':'https://planetarycomputer.microsoft.com/api/stac/v1',
            'Element84':'https://earth-search.aws.element84.com/v1'}

def file_hash(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()

def session():
    from ...infrastructure.secure_http import data_session
    s=data_session(); s.headers['User-Agent']=USER_AGENT;return s

def public_href(url):
    p=urlparse(url)
    return urlunparse(p._replace(query='',fragment=''))

def json_atomic(path, data):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_name(path.name+'.tmp')
    temp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8');os.replace(temp,path)

def month_interval(year, month):
    return f'{year:04d}-{month:02d}-01T00:00:00Z/{year:04d}-{month:02d}-{calendar.monthrange(year,month)[1]:02d}T23:59:59Z'

def _stac_intersects(geometry):
    """Orient Polygon/MultiPolygon rings to RFC 7946 winding (CCW exterior)."""
    if not isinstance(geometry, dict):
        return geometry
    try:
        from shapely.geometry import shape, mapping
        from shapely.geometry.polygon import orient
        geom = shape(geometry)
        if geom.geom_type in ('Polygon', 'MultiPolygon') and not geom.is_empty:
            return mapping(orient(geom, sign=1.0))
    except Exception:
        pass
    return geometry

def search_imagery(area, year, months, sensor, provider, log=lambda x:None, cancelled=lambda:False):
    endpoint=CATALOGS[provider]
    collection='sentinel-2-l2a' if sensor=='Sentinel-2' else 'landsat-c2-l2'
    intersects=_stac_intersects(area.wgs84)
    records=[];seen=set();http=session();rejected_coverage=0;total_catalog=0;skipped_platform=0
    for month_index,month in enumerate(sorted(months)):
        report(log,month_index,len(months),"Scene search: completed months")
        if cancelled(): raise InterruptedError('Search cancelled')
        body={'collections':[collection],'intersects':intersects,'datetime':month_interval(year,month),'limit':100}
        log(f'Searching {provider}: {sensor}, {year}-{month:02d}')
        url=endpoint+'/search';method='POST';payload=body
        month_raw=0;month_kept=0;month_rejected_cov=0;month_skipped_plat=0
        while url:
            r=http.request(method,url,json=payload if method=='POST' else None,timeout=(15,90));r.raise_for_status();data=r.json()
            features=data.get('features',[])
            month_raw+=len(features);total_catalog+=len(features)
            for item in features:
                item.setdefault('collection',collection);require_sr(item)
                if item['collection']!=collection:raise ValueError('Catalog returned an unexpected product collection')
                platform=item.get('properties',{}).get('platform','')
                if sensor=='Landsat 8' and platform not in ('landsat-8','landsat8'):month_skipped_plat+=1;skipped_platform+=1;continue
                if sensor=='Landsat 9' and platform not in ('landsat-9','landsat9'):month_skipped_plat+=1;skipped_platform+=1;continue
                if item['id'] not in seen:
                    seen.add(item['id']);item['_provider']=provider;item['_month']=month
                    item['_roi_coverage_percent']=footprint_coverage(area.wgs84,item.get('geometry'))
                    if qualifies(item['_roi_coverage_percent']):records.append(item);month_kept+=1
                    else:rejected_coverage+=1;month_rejected_cov+=1
            if len(seen)>=2000:
                raise ValueError('More than 2,000 scene matches. Refine the ROI/month selection; no truncated search will be presented as complete.')
            nxt=next((x for x in data.get('links',[]) if x.get('rel')=='next'),None)
            if nxt:
                url=nxt['href'];method=nxt.get('method','GET');payload=nxt.get('body')
                if method=='POST' and nxt.get('merge'):
                    payload={**body,**(payload or {})}
            else:url=None
            if cancelled():raise InterruptedError('Search cancelled')
        log(f'  {year}-{month:02d}: catalog returned {month_raw}, kept {month_kept} (>95% ROI), excluded {month_rejected_cov} partial/unknown footprint'+(f', skipped {month_skipped_plat} other Landsat platform' if month_skipped_plat else '')+'.')
    report(log,len(months),len(months),'Scene search complete')
    log(f'Found {len(records)} scenes with ROI footprint coverage >95% (from {total_catalog} catalog matches). Excluded {rejected_coverage} partial/unknown footprints'+(f', skipped {skipped_platform} other platform' if skipped_platform else '')+'.')
    if not records and rejected_coverage:
        log('Tip: catalog returned scenes for this ROI, but none covered >95% of the polygon (check if the polygon crosses a tile boundary or is large).')
    elif not records and total_catalog==0:
        log('Tip: catalog returned 0 matching scenes for this ROI, sensor, and selected months/year.')
    return records

def band_assets(item, preset='ALL'):
    assets=item['assets']
    if preset=='ALL':
        chosen=[]
        for key,asset in assets.items():
            lowered=key.lower();roles=set(asset.get('roles',[]));kind=asset.get('type','').lower()
            if lowered in ('visual','preview','thumbnail','rendered_preview','tilejson') or roles & {'thumbnail','overview','tiles'}:continue
            if lowered.endswith('-jp2') and key[:-4] in assets:continue  # alternative encoding of the same band
            extension=Path(urlparse(asset.get('href','')).path).suffix.lower()
            if roles & {'data','metadata'} or any(t in kind for t in ('tiff','jpeg2000','netcdf','xml','json','text/plain')) or extension in ('.tif','.tiff','.jp2','.xml','.json','.txt','.nc'):
                chosen.append((key,asset))
        if not chosen:raise ValueError('No downloadable band/quality/metadata assets in source item')
        return chosen
    if 'B04'  in assets:
        keys=['B04','B03','B02'] if preset=='RGB' else (['B04','B03','B02','SCL','product-metadata'] if preset=='PREVIEW' else ['B01','B02','B03','B04','B05','B06','B07','B08','B8A','B09','B11','B12','SCL'])
    else:
        keys=['red','green','blue'] if preset=='RGB' else (['red','green','blue','scl','product_metadata'] if preset=='PREVIEW' else ['coastal','blue','green','red','rededge1','rededge2','rededge3','nir','nir08','nir09','swir16','swir22','scl','qa_pixel','qa_radsat'])
    keys=[k for k in keys if k in assets]
    if not keys:raise ValueError('No supported reflectance assets in this item')
    if preset=='RGB' and len(keys)!=3:raise ValueError('Source item does not contain all three RGB bands')
    if preset=='PREVIEW' and not ('SCL' in keys or 'scl' in keys):raise ValueError('Sentinel-2 SCL is required for the approved RGB preview mask')
    return [(k,assets[k]) for k in keys]

def download_scenes(items,preset,folder,log=lambda x:None,cancelled=lambda:False):
    if preset!='ALL':raise ValueError('RGB-only acquisition is disabled. Download ALL available source bands.')
    for item in items:require_sr(item)
    total=sum(len(band_assets(i,preset)) for i in items);completed=0
    report(log,0,total,'Original acquisition: asset work units')
    root=Path(folder);root.mkdir(parents=True,exist_ok=True);http=session();done=[]
    for item in items:
        scene_name=scene_folder_name(item)
        if scene_name in ('','.','..'):raise ValueError('Unsafe source scene identifier')
        scene=root/scene_name;scene.mkdir(exist_ok=True)
        metadata=copy.deepcopy({k:v for k,v in item.items() if not k.startswith('_')})
        for a in metadata.get('assets',{}).values():a['href']=public_href(a['href'])
        json_atomic(scene/'source-item.json',metadata)
        for key,asset in band_assets(item,preset):
            if cancelled():raise InterruptedError('Download cancelled; completed verified assets are reusable')
            href=public_href(asset['href']);suffix=Path(urlparse(href).path).suffix or '.tif'
            if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]*',key):raise ValueError('Unsafe source asset identifier')
            filename=key if key.lower().endswith(suffix.lower()) else key+suffix
            target=scene/filename;receipt=target.with_suffix(target.suffix+'.receipt.json')
            if target.exists() and receipt.exists():
                info=json.loads(receipt.read_text());digest=file_hash(target)
                if info.get('source')==href and digest==info.get('sha256'):
                    log(f'Cache verified: {item["id"]} / {key}');done.append(str(target));completed+=1;report(log,completed,total,f'Assets verified: {completed}/{total}');continue
            # Restart incomplete assets. Never append unvalidated bytes from a different source revision.
            part=target.with_suffix(target.suffix+'.part');headers={'Accept-Encoding':'identity'}
            url=sign_asset(href,http)
            with http.get(url,headers=headers,stream=True,timeout=(20,120)) as response:
                response.raise_for_status()
                if response.status_code!=200:raise IOError('Source did not return a complete original asset')
                log(f'Downloading original asset: {item["id"]} / {key}')
                expected=int(response.headers.get('Content-Length','0'))
                count=0;report(log,completed,total,f'Asset {completed+1}/{total}: {key}')
                with part.open('wb') as f:
                    for block in response.iter_content(1024*1024):
                        if cancelled():raise InterruptedError('Download cancelled; .part retained')
                        f.write(block);count+=len(block)
                        fraction=min(count/expected,.99) if expected else 0
                        report(log,completed+fraction,total,f'Asset {completed+1}/{total}: {key} · {count:,} / {expected:,} bytes' if expected else f'Asset {completed+1}/{total}: {key} · {count:,} bytes (size unknown)')
                if expected and count!=expected:raise IOError('Incomplete transfer; original file has not been finalized')
            digest=file_hash(part)
            os.replace(part,target)
            json_atomic(receipt,{'source':href,'transport':http_asset_url(href),'sha256':digest,'bytes':target.stat().st_size,
                                'provider':item['_provider'],'scene':item['id'],'asset':key,'collection':item['collection'],'product':product_label(item),
                                'acquired':item.get('properties',{}).get('datetime'),'original_bytes':True})
            log(f'Saved original: {target.name} ({target.stat().st_size/1048576:.1f} MiB)');done.append(str(target));completed+=1;report(log,completed,total,f'Assets complete: {completed}/{total}')
    return done

def _download_icesat_part(area,start,end,folder,threshold=None,log=lambda x:None,request_end_utc=None,transport=None,cancelled=lambda:False):
    import numpy as np
    from datetime import datetime
    from .atl_transport import ATL24Transport,save_points
    if threshold is None or not np.isfinite(threshold) or not 0<=threshold<=1:raise ValueError('Choose a confidence threshold between0 and1 before downloading ATL24')
    polygon=area.wgs84
    if polygon['type']!='Polygon':raise ValueError('The ICESat-2 connector requires a single Polygon;MultiPolygon is not supported yet.')
    log('ATL24 request uses the polygon exterior only;local spatial filtering is disabled. Interior rings omitted: '+str(len(polygon['coordinates'])-1))
    from shapely.geometry import Polygon
    ring=list(polygon['coordinates'][0])
    if not Polygon(ring).exterior.is_ccw:
        ring.reverse();log('ATL24 request vertex order corrected to counter-clockwise;study boundary unchanged.')
    parms=dict(poly=[dict(lon=x,lat=y) for x,y in ring],t0=start+'T00:00:00Z',t1=request_end_utc or end+'T23:59:59Z',atl24=dict(class_ph=[40],confidence_threshold=float(threshold)))
    output=Path(folder)/('r-'+__import__('uuid').uuid4().hex[:12]);output.mkdir(parents=True,exist_ok=False)
    own=transport is None;client=transport or ATL24Transport(log,cancelled)
    try:
        path=client.request(parms,output)
        if path is None:return None
        parms['output']=dict(path=str(path),format='geoparquet',open_on_complete=False)
        return save_points(path,area,start,end,threshold,parms,output,log,cancelled)
    finally:
        if own:client.close()


def download_icesat(area,start,end,folder,threshold=None,log=lambda x:None,cancelled=lambda:False):
    from .yearly_icesat import download
    from .atl_transport import ATL24Transport
    client=ATL24Transport(log,cancelled)
    def fetch(*args,**kwargs):return _download_icesat_part(*args,**kwargs,transport=client,cancelled=cancelled)
    try:return download(area,start,end,folder,threshold=threshold,log=log,cancelled=cancelled,fetch=fetch)
    finally:client.close()
