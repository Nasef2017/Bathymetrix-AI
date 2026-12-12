"""Persistent, verified PNG display previews; original imagery remains separate."""
import hashlib
import json
import os
import re
import uuid
from pathlib import Path
from .qt_compat import QBuffer,QIODevice
from .qt_compat import QImage
from ...core.studio_adapters.providers import public_href
from ...core.studio_adapters.preview_process import render_scene
from ...core.studio_adapters.progress import report

CACHE_SCHEMA=1

def cache_identity(item,area,viewport,size,scl_mask=False):
    # Ignore access-token rotation, but invalidate on source/ROI/render input changes.
    assets={key:{k:(public_href(v) if k=="href" else v) for k,v in value.items()}
            for key,value in item.get("assets",{}).items()}
    identity={"schema":CACHE_SCHEMA,"renderer":"rgb-roi-nearest-dn-common-2-98-v2",
              "scl_mask_enabled":bool(scl_mask),"scene":item.get("id"),"collection":item.get("collection"),"provider":item.get("_provider"),
              "properties":item.get("properties",{}),"geometry":item.get("geometry"),"assets":assets,
              "roi":area.wgs84,"viewport":list(viewport),"size":list(size)}
    return hashlib.sha256(json.dumps(identity,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()

def paths_for(cache_dir,item,key):
    # Full scene IDs plus UUID temporary suffixes exceeded MAX_PATH on Windows.
    # The full cache digest is sufficient; scene metadata stays in the receipt.
    stem=key
    root=Path(cache_dir)
    return root/(stem+".png"),root/(stem+".json")

def check_cancelled(cancelled):
    if cancelled():raise InterruptedError("Preview superseded")

def render_cached_scene(item,area,viewport,size,cache_dir,log=lambda x:None,cancelled=lambda:False,scl_mask=False,originals=None):
    check_cancelled(cancelled)
    from .local_preview import resolve
    local=resolve(item,originals,scl_mask);key=cache_identity(item,area,viewport,size,scl_mask)
    if local:key=hashlib.sha256((key+json.dumps(local[1],sort_keys=True)).encode()).hexdigest()
    png,receipt=paths_for(cache_dir,item,key)
    if png.is_file() and receipt.is_file():
        try:
            data=json.loads(receipt.read_text(encoding="utf-8"));payload=png.read_bytes()
            if data["schema"]!=CACHE_SCHEMA or data["key"]!=key or hashlib.sha256(payload).hexdigest()!=data["png_sha256"]:
                raise ValueError("Preview cache integrity mismatch")
            image=QImage.fromData(payload,"PNG").convertToFormat(QImage.Format_RGBA8888)
            result=data["result"]
            if image.isNull() or (image.width(),image.height())!=(result["width"],result["height"]):
                raise ValueError("Invalid preview image dimensions")
            check_cancelled(cancelled)
            # PyQt sip pointers need an explicit byte count (unlike PySide buffers).
            result.update(rgba=image.constBits().asstring(image.sizeInBytes()),cache_hit=True,cache_path=str(png),cache_metadata_path=str(receipt))
            report(log,4,4,"Cached RGB preview verified")
            log("Scene RGB cache hit: "+str(png));return result
        except (ValueError,KeyError,TypeError,OSError):
            check_cancelled(cancelled)
            log("Scene RGB cache could not be verified; rebuilding: "+str(item["id"]))
    if local:
        log("Reading downloaded RGB bands locally: "+item["id"]);result=render_scene(local[0],area,viewport,size,log,cancelled,scl_mask=scl_mask,local_sources=local[1])
    else:result=render_scene(item,area,viewport,size,log,cancelled,scl_mask=scl_mask)
    check_cancelled(cancelled)
    if result.get("empty"):return result
    image=QImage(result["rgba"],result["width"],result["height"],result["width"]*4,QImage.Format_RGBA8888)
    buffer=QBuffer();buffer.open(QIODevice.WriteOnly)
    if not image.save(buffer,"PNG"):raise OSError("Could not encode preview cache PNG")
    payload=bytes(buffer.data());metadata={k:v for k,v in result.items() if k!="rgba"}
    record={"schema":CACHE_SCHEMA,"key":key,"png_sha256":hashlib.sha256(payload).hexdigest(),
            "kind":"Derived RGB display preview; not a source band or scientific output",
            "crs":"EPSG:3857","roi":area.wgs84,"result":metadata}
    png.parent.mkdir(parents=True,exist_ok=True)
    suffix="p-"+uuid.uuid4().hex[:12];temp_png=png.parent/(suffix+".png.tmp");temp_json=receipt.parent/(suffix+".json.tmp")
    try:
        temp_png.write_bytes(payload);temp_json.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding="utf-8")
        check_cancelled(cancelled)
        os.replace(temp_png,png);os.replace(temp_json,receipt)
    finally:
        temp_png.unlink(missing_ok=True);temp_json.unlink(missing_ok=True)
    report(log,4,4,"RGB preview cached and verified")
    log("Scene RGB cached: "+str(png))
    return dict(result,cache_hit=False,cache_path=str(png),cache_metadata_path=str(receipt))
