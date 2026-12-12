"""Height metadata for display only; no sign/datum/depth conversion."""
import csv,json,math
from pathlib import Path
REFERENCE='EGM2008 geoid; signed height, not tide-corrected water depth'

def finite(value):
    try:return float(value) if math.isfinite(float(value)) else None
    except (ValueError,TypeError):return None

def hydrate(atl,project):
    if atl and isinstance(atl.get('height_reference'),str) and '≈' in atl.get('height_reference','') and 'EGM2008' in atl.get('height_reference',''):
        atl['height_reference']=REFERENCE
    if not atl or atl.get('_height_checked') or len(atl.get('heights',[]))==atl.get('count'):return
    atl['_height_checked']=True
    try:
        path=Path(atl['path']).resolve()
        if not path.is_relative_to(Path(project).resolve()):raise ValueError('Point CSV lies outside current project')
        with path.open(encoding='utf-8',newline='') as stream:
            reader=csv.DictReader(stream);field=next((key for key in ('ortho_h','h_ortho') if key in (reader.fieldnames or [])),None);rows=list(reader)
        if not field or len(rows)!=atl['count']:raise ValueError('Height column or matching rows unavailable')
        for row,lon,lat in zip(rows,atl['longitude'],atl['latitude']):
            if not math.isclose(float(row['longitude']),lon,abs_tol=1e-10) or not math.isclose(float(row['latitude']),lat,abs_tol=1e-10):raise ValueError('CSV coordinates differ from loaded point rows')
        atl['heights']=[finite(row[field]) for row in rows];atl['height_field']=field
        provenance=path.with_name('atl24_provenance.json')
        source=json.loads(provenance.read_text(encoding='utf-8')) if provenance.exists() else {}
        atl['height_reference']=REFERENCE if source.get('endpoint')=='atl24x' else 'Vertical reference not verified in source metadata'
    except (OSError,ValueError,KeyError,TypeError):
        atl['heights']=[None]*atl.get('count',0);atl['height_reference']='Height/vertical reference unavailable; no value inferred'
