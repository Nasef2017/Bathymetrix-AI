from .progress import report
"""NOAA VIIRS monthly Kd490 discovery and polygon-area-weighted month ranking."""
import datetime as dt
import hashlib
import json
import math
from pathlib import Path
import numpy as np
from pyproj import Geod
from shapely.geometry import shape,box
from shapely.geometry.polygon import orient
from .providers import session,json_atomic
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

BASE="https://oceanwatch.pifsc.noaa.gov/erddap"
DATASET="noaa_snpp_kd490_monthly"
VARIABLE="kd_490"
SOURCE={"provider":"NOAA OceanWatch / STAR","sensor":"VIIRS","platform":"Suomi-NPP","dataset":DATASET,
        "resolution":"0.0375 degrees (~4 km)","units":"m-1","catalog":BASE+"/info/"+DATASET+"/index.html",
        "algorithm":"Area-weighted spatial mean of valid monthly grid cells intersecting the ROI; ascending rank",
        "purpose":"Month recommendation only, not an SDB depth product"}

def geodesic_area(geometry):
    if geometry.is_empty:return 0.
    if geometry.geom_type=="Polygon":return abs(Geod(ellps="WGS84").geometry_area_perimeter(orient(geometry,sign=1))[0])
    if geometry.geom_type in ("MultiPolygon","GeometryCollection"):return sum(geodesic_area(g) for g in geometry.geoms)
    return 0.  # Touching a cell edge/vertex contributes no area

def rank_months(records):
    valid=[r for r in records if r.get("kd_mean") is not None and math.isfinite(r["kd_mean"]) and r["kd_mean"]>0]
    valid.sort(key=lambda r:(r["kd_mean"],r["month"]))
    for r in records:r["rank"]=None
    for rank,r in enumerate(valid,1):r["rank"]=rank
    return [r["month"] for r in valid]

def grid_weights(geometry,latitudes,longitudes,half_lat,half_lon):
    roi=shape(geometry);weights={};total=geodesic_area(roi)
    for y,lat in enumerate(latitudes):
        for x,lon in enumerate(longitudes):
            lon=lon-360 if lon>180 else lon
            intersection=roi.intersection(box(lon-half_lon,lat-half_lat,lon+half_lon,lat+half_lat))
            weight=geodesic_area(intersection)
            if weight>0:weights[(round(float(lat),8),round(float(lon),8))]=weight
    return weights,total

def weighted_month(rows,column_names,weights,total):
    lat_col=column_names.index("latitude");lon_col=column_names.index("longitude");value_col=column_names.index(VARIABLE)
    weighted=0.;valid_area=0.;valid_cells=0;seen=set();cells=[]
    for row in rows:
        lat=float(row[lat_col]);lon=float(row[lon_col]);lon=lon-360 if lon>180 else lon
        key=(round(lat,8),round(lon,8));weight=weights.get(key,0)
        if weight<=0 or key in seen:continue
        seen.add(key)
        try:value=float(row[value_col])
        except (TypeError,ValueError):continue
        # ERDDAP returns unpacked physical values. Do not reapply packed NetCDF scale/range attributes.
        if not math.isfinite(value) or value<=0:continue
        weighted+=value*weight;valid_area+=weight;valid_cells+=1
        cells.append(dict(latitude=lat,longitude=lon,kd_490=value,overlap_area_m2=weight))
    return {"contributing_cells":cells,"kd_mean":weighted/valid_area if valid_area else None,"valid_cells":valid_cells,
            "valid_area_m2":valid_area,"roi_area_m2":total,
            "coverage_percent":min(100.,100*valid_area/total) if total else 0.}

def _json(http,url,cancelled):
    if cancelled():raise InterruptedError("NOAA request cancelled")
    response=http.get(url,timeout=(12,50));response.raise_for_status()
    if cancelled():raise InterruptedError("NOAA request cancelled")
    return response.json()

def fetch_ranking(area,year,folder,log=lambda x:None,cancelled=lambda:False):
    root=Path(folder);root.mkdir(parents=True,exist_ok=True);http=session()
    http.mount(BASE,HTTPAdapter(max_retries=Retry(total=2,connect=2,read=0,status=2,backoff_factor=.7,allowed_methods=["GET"],status_forcelist=[429,500,502,503,504])))
    axes_path=root/"noaa-axes.json";cached=json.loads(axes_path.read_text()) if axes_path.exists() else None
    now=dt.datetime.now(dt.timezone.utc)
    fresh=cached and not cached.get("invalidated") and (now-dt.datetime.fromisoformat(cached["checked_at"])).total_seconds()<86400
    if fresh:
        axes=cached;log("NOAA axes/catalog cache: "+axes["checked_at"])
    else:
        log("Checking NOAA VIIRS monthly catalog and actual available dates…")
        info=_json(http,BASE+"/info/"+DATASET+"/index.json",cancelled)
        axes={"info":info,"checked_at":now.isoformat()}
        for name in ("time","latitude","longitude"):
            log("Reading NOAA "+name+" axis")
            data=_json(http,BASE+"/griddap/"+DATASET+".json?"+name,cancelled)
            axes[name]=[r[0] for r in data["table"]["rows"]]
        json_atomic(axes_path,axes)
    latitudes=np.asarray(axes["latitude"],dtype=float);longitudes=np.asarray(axes["longitude"],dtype=float)
    half_lat=abs(float(np.median(np.diff(latitudes))))/2;half_lon=abs(float(np.median(np.diff(longitudes))))/2
    west,south,east,north=shape(area.wgs84).bounds
    lat_indices=np.where((latitudes>=south-half_lat)&(latitudes<=north+half_lat))[0]
    normalized=np.where(longitudes>180,longitudes-360,longitudes)
    lon_indices=np.where((normalized>=west-half_lon)&(normalized<=east+half_lon))[0]
    if not len(lat_indices) or not len(lon_indices):raise ValueError("ROI is outside the NOAA grid")
    if len(lat_indices)*len(lon_indices)>100000:raise ValueError("NOAA ROI subset exceeds 100,000 cells. Refine the study polygon; no grid decimation is applied.")
    log("Measuring exact ROI overlap with NOAA grid cells…")
    weights,total=grid_weights(area.wgs84,latitudes[lat_indices],longitudes[lon_indices],half_lat,half_lon)
    groups=np.split(lon_indices,np.where(np.diff(lon_indices)>1)[0]+1)
    by_month={}
    for index,label in enumerate(axes["time"]):
        date=dt.datetime.fromisoformat(label.replace("Z","+00:00"))
        if date.year==year:
            if date.month in by_month:raise ValueError("Ambiguous NOAA monthly timestamps; explicit product review required")
            by_month[date.month]=(index,label)
    records=[];failures=[]
    for month in range(1,13):
        report(log,month-1,12,"NOAA: months checked")
        if cancelled():raise InterruptedError("NOAA ranking cancelled")
        base={"month":month,"kd_mean":None,"coverage_percent":0.,"valid_cells":0,"rank":None}
        if month not in by_month:
            records.append({**base,"status":"Not available in source catalog"});continue
        index,label=by_month[month];log(f"NOAA Kd490: {year}-{month:02d}")
        rows=[];queries=[]
        try:
            for group in groups:
                query=f"{VARIABLE}[({label})][{int(lat_indices[0])}:1:{int(lat_indices[-1])}][{int(group[0])}:1:{int(group[-1])}]"
                url=BASE+"/griddap/"+DATASET+".json?"+query;queries.append(url)
                key=hashlib.sha256(url.encode()).hexdigest()
                path=root/(key+".json")
                if path.exists():
                    payload=json.loads(path.read_text())
                    age=(now-dt.datetime.fromisoformat(payload["fetched_at"])).total_seconds()
                else:payload=None;age=math.inf
                if age<86400:table=payload["data"]["table"]
                else:
                    data=_json(http,url,cancelled);table=data["table"];json_atomic(path,{"fetched_at":now.isoformat(),"url":url,"data":data})
                if table.get("columnUnits",[None])[-1] not in ("m-1","m^-1","1/m"):
                    raise ValueError("Unexpected NOAA Kd490 units; values were not ranked")
                names=table["columnNames"]
                time_col=names.index("time")
                if any(str(row[time_col])[:7]!=f"{year:04d}-{month:02d}" for row in table["rows"]):
                    axes["invalidated"]=True;json_atomic(axes_path,axes)
                    raise ValueError("NOAA returned a different month; refresh catalog before ranking")
                rows.extend(table["rows"])
            stats=weighted_month(rows,names,weights,total)
            records.append({**base,**stats,"timestamp":label,"queries":queries,"status":"Available" if stats["kd_mean"] is not None else "No valid Kd490 within ROI"})
        except InterruptedError:raise
        except Exception as error:
            failures.append(month);records.append({**base,"timestamp":label,"status":"Request failed","error":str(error)})
            log(f"NOAA month {month}: request failed; no fabricated value")
    report(log,12,12,"NOAA: 12 months checked")
    order=rank_months(records)
    result={"source":SOURCE,"year":year,"roi":area.wgs84,"months":records,"order":order,"complete":not failures,
            "cell_half_size_degrees":[half_lon,half_lat],"failed_months":failures,"catalog_checked_at":axes["checked_at"],"latest_available_timestamp":axes["time"][-1],
            "warning":"Coverage uses valid cell overlap / full ROI area (including any land). Coarse VIIRS cells do not resolve Sentinel-2 pixel-scale clarity. No minimum-coverage exclusion was applied."}
    key=hashlib.sha256(json.dumps({"roi":area.wgs84,"year":year},sort_keys=True).encode()).hexdigest()[:20]
    json_atomic(root/("ranking-"+key+".json"),result)
    log(f"NOAA ranking: {len(order)} valid months; failed requests: {len(failures)}")
    return result

def contributing_features(result,month):
    record=next((v for v in (result or {}).get('months',[]) if v['month']==month),{})
    half=(result or {}).get('cell_half_size_degrees')
    if not half:return []
    from shapely.geometry import mapping
    hx,hy=half;features=[]
    for cell in record.get('contributing_cells',[]):
        lon,lat=cell['longitude'],cell['latitude']
        features.append(dict(type='Feature',geometry=mapping(box(lon-hx,lat-hy,lon+hx,lat+hy)),properties={**cell,'month':str(result['year'])+'-'+str(month).zfill(2)}))
    return features
