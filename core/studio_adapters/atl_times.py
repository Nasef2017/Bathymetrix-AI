"""Read source ATL24 Unix/UTC timestamps; never infer dates from request bounds."""
import csv,math,re,numbers
from pathlib import Path
import pandas as pd

UNIX_JULIAN_DAY=2440588
NANOSECONDS_PER_DAY=86400000000000

def utc_time(value):
    try:
        if value is None or isinstance(value,bool):return None
        if isinstance(value,numbers.Integral) or isinstance(value,str) and re.fullmatch(r'[+-]?\d+',value.strip()):
            stamp=pd.to_datetime(int(value),unit='ns',utc=True)
        elif isinstance(value,numbers.Real):return None  # floating ns lose precision; no epoch/unit guess
        else:
            stamp=pd.Timestamp(value)
            if pd.isna(stamp):return None
            stamp=stamp.tz_localize('UTC') if stamp.tzinfo is None else stamp.tz_convert('UTC')
        if pd.isna(stamp):return None
        _=stamp.value
        return stamp.isoformat()
    except (ValueError,TypeError,OverflowError):return None

def julian_day(value):
    stamp=utc_time(value)
    return int(pd.Timestamp(stamp).value//NANOSECONDS_PER_DAY)+UNIX_JULIAN_DAY if stamp else None

def from_dataframe(points):
    if 'time_ns' in points.columns:values=points['time_ns'].tolist();field='time_ns'
    elif isinstance(points.index,pd.DatetimeIndex) or points.index.name=='time_ns':values=points.index.tolist();field=points.index.name or 'datetime index'
    else:values=[None]*len(points);field=None
    return [utc_time(value) for value in values],field

def hydrate(atl,project):
    if not atl:return
    count=atl.get('count',0)
    if atl.get('_times_checked') and len(atl.get('_time_days',[]))==count:return
    values=atl.get('timestamps_utc',[]);field=atl.get('time_field')
    if len(values)!=count:
        values=[None]*count
        try:
            path=Path(atl['path']).resolve()
            if not path.is_relative_to(Path(project).resolve()):raise ValueError('Timestamp CSV outside current project')
            with path.open(encoding='utf-8',newline='') as stream:
                reader=csv.DictReader(stream)
                if 'time_ns' not in (reader.fieldnames or []):raise ValueError('No documented source timestamp field')
                rows=list(reader)
            if not len(rows)==count==len(atl['longitude'])==len(atl['latitude']):raise ValueError('Point timestamp row count mismatch')
            for row,lon,lat in zip(rows,atl['longitude'],atl['latitude']):
                if not math.isclose(float(row['longitude']),float(lon),rel_tol=0,abs_tol=1e-10) or not math.isclose(float(row['latitude']),float(lat),rel_tol=0,abs_tol=1e-10):raise ValueError('Timestamp coordinates differ from loaded rows')
            values=[row['time_ns'] for row in rows];field='time_ns'
        except (OSError,ValueError,KeyError,TypeError):values=[None]*count;field=None
    atl['timestamps_utc']=[utc_time(value) for value in values]
    atl['_time_days']=[julian_day(value) for value in atl['timestamps_utc']]
    atl['time_field']=field;atl['time_reference']='UTC';atl['_times_checked']=True
