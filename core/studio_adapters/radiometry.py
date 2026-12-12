"""Decode documented source encodings once; QA values stay categorical."""
import re
from defusedxml import ElementTree as ET

S2_IDS={"B01":0,"B02":1,"B03":2,"B04":3,"B05":4,"B06":5,"B07":6,"B08":7,"B8A":8,"B09":9,"B10":10,"B11":11,"B12":12}
ALIASES={"coastal":"B01","blue":"B02","green":"B03","red":"B04","rededge1":"B05","rededge2":"B06","rededge3":"B07","nir":"B08","nir08":"B08","nir09":"B09","swir16":"B11","swir22":"B12"}
QA={"scl","qa_pixel","qa_radsat","qa_aerosol","cloud","snow","cloud_probability","snow_probability"}

def spectral(item,key):
    if item.get("collection")=="sentinel-2-l2a":return key.upper() in S2_IDS or key.lower() in ALIASES
    return key.lower() in {"coastal","blue","green","red","nir08","swir16","swir22"} or bool(re.fullmatch(r"SR_B[1-7]",key.upper()))

def parameters(item,key,src,metadata=None):
    qa=key.lower() in QA or key.lower().startswith("qa_")
    quantity="qa_codes" if qa else "surface_reflectance" if spectral(item,key) else "source_units"
    if qa:return dict(scale=1.,offset=0.,quantity=quantity,method="Unchanged categorical values",fill=src.nodata)
    asset=item["assets"][key];rb=asset.get("raster:bands",[])
    if rb and "scale" in rb[0]:
        return dict(scale=float(rb[0]["scale"]),offset=float(rb[0].get("offset",0)),quantity=quantity,method="STAC raster:bands",fill=rb[0].get("nodata",src.nodata))
    if src.scales[0]!=1 or src.offsets[0]!=0:
        return dict(scale=float(src.scales[0]),offset=float(src.offsets[0]),quantity=quantity,method="Source raster scale/offset",fill=src.nodata)
    if item.get("collection")=="landsat-c2-l2" and spectral(item,key):
        return dict(scale=.0000275,offset=-.2,quantity=quantity,method="USGS Collection 2 Level-2 SR specification",fill=0)
    if item.get("collection")=="sentinel-2-l2a" and (spectral(item,key) or key.lower() in ("aot","wvp")):
        if not metadata:raise ValueError("Missing Sentinel-2 radiometric metadata; no scale will be guessed")
        tree=ET.parse(metadata);tag=lambda e:e.tag.rsplit("}",1)[-1]
        name="BOA_QUANTIFICATION_VALUE" if spectral(item,key) else key.upper()+"_QUANTIFICATION_VALUE"
        quant=next((float(e.text) for e in tree.iter() if tag(e)==name),None)
        if not quant or quant<=0:raise ValueError("Missing source quantification: "+name)
        offset=0.
        if spectral(item,key):
            band=key.upper() if key.upper() in S2_IDS else ALIASES[key.lower()]
            offset=next((float(e.text) for e in tree.iter() if tag(e)=="BOA_ADD_OFFSET" and e.attrib.get("band_id")==str(S2_IDS[band])),None)
            if offset is None:
                baseline=next((e.text for e in tree.iter() if tag(e)=="PROCESSING_BASELINE"),item.get("properties",{}).get("s2:processing_baseline"))
                if baseline is None or float(baseline)>=4:raise ValueError("Missing required BOA offset; no radiometric guess")
                offset=0.
        return dict(scale=1/quant,offset=offset/quant,quantity=quantity,method="SAFE "+name+" and band offset",fill=0)
    return dict(scale=1.,offset=0.,quantity=quantity,method="Source units retained; no reflectance scaling",fill=src.nodata)
