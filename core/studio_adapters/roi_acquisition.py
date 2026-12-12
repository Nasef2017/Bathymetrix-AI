"""Polygon-only native-grid COG windows, Float32, verified 512px checkpoints."""
from .runtime_paths import project_path
import copy,hashlib,json,math,re,shutil,time
from pathlib import Path
from urllib.parse import urlparse
import requests
import numpy as np
import rasterio
from rasterio.features import geometry_mask
from rasterio.windows import Window,from_bounds,transform as window_transform
from pyproj import Transformer
from shapely.geometry import shape,mapping,box
from shapely.ops import transform
from .providers import session,sign_asset,public_href,file_hash,json_atomic,band_assets,download_scenes
from .products import require_sr
from .radiometry import parameters,spectral
from .progress import report,SliceLog
from .runtime_paths import scene_folder_name

SCHEMA=1
CHUNK=512

def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
def safe(value):return re.sub(r"[^a-zA-Z0-9_.-]","_",str(value))[:160]
def area_folder(project,area):
    legacy=Path(project)/"imagery_roi"/("roi-"+digest(area.wgs84)[:24])
    if (legacy/'roi-index.json').is_file():return legacy
    legacy_img=Path(project)/'img'/('r-'+digest(area.wgs84)[:16])
    if legacy_img.exists():return legacy_img
    return project_path(Path(project), 'Materials/Imagery/Source_Scenes')/('r-'+digest(area.wgs84)[:16])
def cancelled_check(cancelled):
    if cancelled():raise InterruptedError("ROI download cancelled. Verified patches retained; repeat to resume.")

def deduplicate(items,log=lambda x:None):
    groups={}
    for item in items:
        props=item.get("properties",{});tile=props.get("s2:mgrs_tile") or props.get("grid:code")
        if not tile:
            match=re.search(r"(?:_T|_)([0-9]{2}[A-Z]{3})(?:_|$)",item["id"]);tile=match.group(1) if match else None
        if item.get("collection")=="landsat-c2-l2":tile=(props.get("landsat:wrs_path"),props.get("landsat:wrs_row")) if "landsat:wrs_path" in props else None
        key=(item.get("collection"),props.get("platform"),props.get("datetime"),str(tile)) if tile and props.get("datetime") else (item.get("_provider"),item["id"])
        try:baseline=float(props.get("s2:processing_baseline",0))
        except (ValueError,TypeError):baseline=0.
        version=(baseline,str(props.get("created",props.get("updated",""))),item["id"])
        if key not in groups or version>groups[key][0]:groups[key]=(version,item)
    result=[entry[1] for entry in groups.values()]
    if len(result)<len(items):log(f"One processing version per observation/tile: kept {len(result)}, omitted {len(items)-len(result)} duplicates.")
    return result

def valid_file(path,receipt,key):
    try:
        record=json.loads(receipt.read_text(encoding="utf-8"))
        return record if record.get("key")==key and path.is_file() and record["sha256"]==file_hash(path) else None
    except (OSError,ValueError,KeyError):return None

def legacy_file(originals,item,key):
    if originals is None:return None
    asset=item["assets"][key];suffix=Path(urlparse(public_href(asset["href"])).path).suffix or ".tif"
    filename=key if key.lower().endswith(suffix.lower()) else key+suffix
    path=Path(originals)/scene_folder_name(item)/filename
    if not path.is_file():path=Path(originals)/safe(item["id"])/filename
    receipt=path.with_suffix(path.suffix+".receipt.json")
    try:
        data=json.loads(receipt.read_text(encoding="utf-8"))
        if path.is_file() and data.get("source")==public_href(asset["href"]) and data.get("sha256")==file_hash(path):return path
    except (OSError,ValueError):pass
    return None

def probe_range(url,http):
    # Never read a response body if the provider ignores HTTP Range.
    with http.get(url,headers={"Range":"bytes=0-16383","Accept-Encoding":"identity"},stream=True,timeout=(10,30)) as response:
        response.raise_for_status()
        if response.status_code!=206 or not response.headers.get("Content-Range","").startswith("bytes 0-"):
            raise ValueError("Source does not honor partial HTTP Range requests; full-image fallback is disabled")
        return {"etag":response.headers.get("ETag"),"last_modified":response.headers.get("Last-Modified"),"range":response.headers.get("Content-Range")}

def retry(fn,log,cancelled):
    for attempt in range(4):
        cancelled_check(cancelled)
        try:return fn()
        except (rasterio.errors.RasterioIOError,ConnectionError,OSError) as error:
            if isinstance(error,InterruptedError):raise
            response=getattr(error,"response",None)
            if response is not None and response.status_code in (400,401,403,404,410):raise
            if attempt==3:raise RuntimeError("COG window connection failed after retries. Completed patches are safe; repeat download to resume.") from None
            wait=getattr(error,"retry_after",2**attempt)
            log(f"COG connection interrupted; retry {attempt+1}/3. Completed patches retained.")
            report(log,None,None,"Waiting for network / retrying current COG window")
            until=time.monotonic()+wait
            while time.monotonic()<until:
                cancelled_check(cancelled);time.sleep(min(.2,max(0,until-time.monotonic())))

def asset_recipe(item,key,area):
    a=copy.deepcopy(item["assets"][key]);a["href"]=public_href(a["href"])
    return {"schema":SCHEMA,"scene":item["id"],"collection":item.get("collection"),"provider":item.get("_provider"),"asset":key,"source_asset":a,"properties":item.get("properties",{}),"roi":area.wgs84,"chunk":CHUNK,"dtype":"float32","clip":"pixel-center polygon including holes","calibration":"source physical values v1"}

def export_asset(item,key,area,scene,metadata,originals,http,log,cancelled):
    recipe=asset_recipe(item,key,area);identity=digest(recipe)
    output=scene/(safe(key)+".tif");receipt=output.with_suffix(".tif.roi.json")
    if valid_file(output,receipt,identity):log("Verified clipped asset cache: "+key);return output
    local=legacy_file(originals,item,key)
    href=public_href(item["assets"][key]["href"])
    def connection():
        url=str(local) if local else sign_asset(href,http)
        validator={"local_sha256":file_hash(local)} if local else probe_range(url,http)
        return url,validator
    url,validator=retry(connection,log,cancelled)
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",GDAL_HTTP_TIMEOUT="30",GDAL_HTTP_CONNECTTIMEOUT="10",GDAL_HTTP_MAX_RETRY="0",GDAL_CACHEMAX=32*1024*1024,VSI_CACHE=False):
        with rasterio.open(url) as src:
            if not src.crs or src.count!=1:raise ValueError("A georeferenced single-band COG is required: "+key)
            declared="cloud-optimized" in item["assets"][key].get("type","").lower()
            if not local and not (src.tags(ns="IMAGE_STRUCTURE").get("LAYOUT")=="COG" or (declared and src.is_tiled)):
                raise ValueError("Source is not a provider-declared tiled COG; full-image fallback disabled: "+key)
            if src.transform.b!=0 or src.transform.d!=0:raise ValueError("Rotated source grid needs explicit support; no resampling is applied")
            geometry=transform(Transformer.from_crs(4326,src.crs,always_xy=True).transform,shape(area.wgs84))
            clipped=geometry.intersection(box(*src.bounds))
            if clipped.is_empty:raise ValueError("Source band does not intersect the study polygon")
            raw=from_bounds(*clipped.bounds,transform=src.transform)
            col=max(0,math.floor(raw.col_off));row=max(0,math.floor(raw.row_off));right=min(src.width,math.ceil(raw.col_off+raw.width));bottom=min(src.height,math.ceil(raw.row_off+raw.height))
            width=right-col;height=bottom-row
            if width*height>100_000_000:raise ValueError("ROI export exceeds 100 million native pixels per band; refine polygon")
            affine=window_transform(Window(col,row,width,height),src.transform);crs=src.crs
            params=parameters(item,key,src,metadata)
            if not math.isfinite(params["scale"]) or not math.isfinite(params["offset"]):raise ValueError("Non-finite source calibration")
            grid={"transform":list(src.transform),"crs":str(crs),"width":src.width,"height":src.height,"dtype":src.dtypes[0]}
        generation=digest({"recipe":recipe,"validator":validator,"grid":grid,"calibration":params})
        checkpoint=scene/"p"/safe(key)/generation[:24];checkpoint.mkdir(parents=True,exist_ok=True)
        windows=[]
        for y in range(0,height,CHUNK):
            for x in range(0,width,CHUNK):
                w=Window(col+x,row+y,min(CHUNK,width-x),min(CHUNK,height-y))
                inside=geometry_mask([mapping(geometry)],(int(w.height),int(w.width)),window_transform(w,rasterio.Affine(*grid["transform"][:6])),invert=True)
                if inside.any():windows.append((x,y,w))
        if not windows:raise ValueError("Polygon contains no native pixel centers for band "+key)
        profile={"driver":"GTiff","width":width,"height":height,"count":1,"dtype":"float32","crs":crs,"transform":affine,"nodata":float("nan"),"tiled":True,"blockxsize":512,"blockysize":512,"compress":"deflate","predictor":3,"BIGTIFF":"IF_SAFER"}
        temporary=output.with_suffix(".tif.part")
        with rasterio.open(temporary,"w",**profile) as dst:
            for _,window in dst.block_windows(1):dst.write(np.full((int(window.height),int(window.width)),np.nan,dtype="float32"),1,window=window)
            for index,(x,y,w) in enumerate(windows):
                cancelled_check(cancelled);patch=checkpoint/f"{int(w.row_off)}-{int(w.col_off)}.npy";check=patch.with_suffix(".json");patch_key=digest({"generation":generation,"window":[int(w.col_off),int(w.row_off),int(w.width),int(w.height)]})
                record=valid_file(patch,check,patch_key)
                if record:
                    try:
                        data=np.load(patch,allow_pickle=False)
                        if data.dtype!=np.float32 or data.shape!=(int(w.height),int(w.width)):raise ValueError("Invalid patch shape")
                        log(f"Patch cache verified: {key} {index+1}/{len(windows)}")
                    except (OSError,ValueError):record=None
                if not record:
                    def read_window():
                        source=str(local) if local else sign_asset(href,http)
                        if not local:
                            current=probe_range(source,http)
                            for field in ("etag","last_modified","range"):
                                if validator.get(field) and current.get(field)!=validator[field]:raise ValueError("Source revision changed; checkpoint mixing rejected")
                        with rasterio.open(source) as raster:
                            if list(raster.transform)!=grid["transform"] or str(raster.crs)!=grid["crs"] or raster.width!=grid["width"] or raster.height!=grid["height"]:raise ValueError("Source grid changed; patch reuse rejected")
                            values=raster.read(1,window=w,masked=True)
                        inside=geometry_mask([mapping(geometry)],values.shape,window_transform(w,rasterio.Affine(*grid["transform"][:6])),invert=True)
                        valid=inside & ~np.ma.getmaskarray(values) & np.isfinite(values.data)
                        fill=params.get("fill")
                        if isinstance(fill,(int,float)) and math.isfinite(fill):valid &= values.data!=fill
                        if params["quantity"]=="qa_codes" and np.any(np.abs(values.data[valid])>2**24):raise ValueError("QA values cannot be represented exactly as Float32")
                        result=values.data.astype("float32")*params["scale"]+params["offset"];result[~valid]=np.nan;return result
                    data=retry(read_window,log,cancelled);cancelled_check(cancelled)
                    part=patch.with_suffix(".npy.part")
                    with part.open("wb") as stream:np.save(stream,data,allow_pickle=False)
                    part.replace(patch);json_atomic(check,{"key":patch_key,"sha256":file_hash(patch)})
                dst.write(data,1,window=Window(x,y,int(w.width),int(w.height)))
                report(log,index+1,len(windows),f"{key}: verified ROI patches {index+1}/{len(windows)}")
            dst.update_tags(BATHYMETRIX_REPRESENTATION="physical",BATHYMETRIX_QUANTITY=params["quantity"],BATHYMETRIX_SCALING_APPLIED="true",SOURCE_SCENE=item["id"],SOURCE_BAND=key)
            dst.set_band_description(1,key+" · "+params["quantity"])
        cancelled_check(cancelled);temporary.replace(output)
        json_atomic(receipt,{"key":identity,"sha256":file_hash(output),"recipe":recipe,"source_validator":validator,"source_grid":grid,"calibration":params,"patches":len(windows),"output":{"dtype":"float32","width":width,"height":height,"transform":list(affine),"crs":str(crs),"nodata":"NaN","outside_polygon":"NoData","native_resolution_preserved":True}})
    log("Saved clipped Float32: "+key);return output

def download_roi(items,area,root,log=lambda x:None,cancelled=lambda:False,originals=None):
    items=deduplicate(items,log)
    for item in items:require_sr(item)
    root=Path(root);root.mkdir(parents=True,exist_ok=True);http=session();files=[]
    index_path=root/"roi-index.json"
    try:index=json.loads(index_path.read_text(encoding="utf-8"))
    except (OSError,ValueError):index={"schema":SCHEMA,"roi":area.wgs84,"scenes":{}}
    if digest(index.get("roi"))!=digest(area.wgs84):raise ValueError("ROI export directory belongs to a different polygon")
    for scene_index,item in enumerate(items):
        cancelled_check(cancelled);scene=root/scene_folder_name(item);scene.mkdir(exist_ok=True)
        assets=band_assets(item,"ALL");raster=[];metadata_assets={};unavailable=[]
        for key,asset in assets:
            suffix=Path(urlparse(asset["href"]).path).suffix.lower();kind=asset.get("type","").lower()
            if suffix in (".tif",".tiff") or "tiff" in kind:raster.append((key,asset))
            elif suffix in (".jp2",".j2k") or "jpeg2000" in kind:
                if spectral(item,key):raise ValueError("Spectral band lacks a COG asset: "+key)
                unavailable.append({"asset":key,"reason":"Non-COG companion; full raster download forbidden"})
            else:metadata_assets[key]=asset
        metadata_root=scene/"m";metadata_scene=metadata_root/scene_folder_name(item)
        if metadata_assets:
            metadata_scene.mkdir(parents=True,exist_ok=True)
            for key,asset in metadata_assets.items():
                local=legacy_file(originals,item,key)
                if local:
                    dest=metadata_scene/local.name;shutil.copy2(local,dest);shutil.copy2(local.with_suffix(local.suffix+".receipt.json"),dest.with_suffix(dest.suffix+".receipt.json"))
            metadata_item={**item,"assets":metadata_assets}
            report(log,None,None,"Fetching source metadata (not raster scenes)")
            for metadata_key,metadata_asset in metadata_assets.items():
                one={**metadata_item,"assets":{metadata_key:metadata_asset}}
                try:files.extend(retry(lambda:download_scenes([one],"ALL",metadata_root,lambda message:log(message),cancelled),log,cancelled))
                except requests.HTTPError as error:
                    if error.response is None or error.response.status_code not in (404,410):raise
                    unavailable.append({"asset":metadata_key,"reason":"Source metadata unavailable (HTTP "+str(error.response.status_code)+")"})
                    log("Source metadata unavailable: "+metadata_key+". Recorded; radiometric metadata will not be guessed.")
        metadata=None
        for key in ("product-metadata","product_metadata"):
            if key in metadata_assets:
                suffix=Path(urlparse(metadata_assets[key]["href"]).path).suffix or ".xml";metadata=metadata_scene/(key+suffix);break
        clean=copy.deepcopy({k:v for k,v in item.items() if not k.startswith("_")})
        for asset in clean.get("assets",{}).values():asset["href"]=public_href(asset["href"])
        json_atomic(scene/"source-item.json",clean)
        record=index["scenes"].setdefault(item["id"],{"assets":{},"unavailable":[]});record["unavailable"]=unavailable
        if unavailable:log(f"{len(unavailable)} non-COG/unavailable companions omitted and explicitly listed; recorded in roi-index.json. No full-raster fallback.")
        total=max(1,len(items)*max(1,len(raster)))
        for asset_index,(key,asset) in enumerate(raster):
            stage=SliceLog(log,100*(scene_index+asset_index/max(1,len(raster)))/len(items),100*(scene_index+(asset_index+1)/max(1,len(raster)))/len(items))
            output=export_asset(item,key,area,scene,metadata,originals,http,stage,cancelled);report(stage,1,1,"Clipped band verified: "+key);files.append(str(output));record["assets"][key]=str(output)
            json_atomic(index_path,index)
    report(log,1,1,"All selected COG ROI exports verified")
    return files
