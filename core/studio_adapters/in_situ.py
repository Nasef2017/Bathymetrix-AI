"""Audited local survey intake; explicit CRS/datum, unit training weights, no clipping."""
import csv,json,math,hashlib,shutil,uuid
from pathlib import Path
from pyproj import CRS,Transformer
from .control_points import load,file_identity
from .tidal_datum import prepare
from .spatial_correction import write_json,sha

def is_insitu(data):return (data.get('atl') or {}).get('source_kind')=='insitu'
def signature(area,epsg,dataset):return hashlib.sha256(json.dumps(dict(area=area,epsg=epsg,dataset=dataset),sort_keys=True).encode()).hexdigest()
def normalize(project,spec,*,cancelled=lambda:False,progress=lambda e:None):
    project=Path(project);data=json.loads((project/'project.json').read_text(encoding='utf-8'))
    if not data.get('area'):raise ValueError('Choose the study area before adding reference points')
    crs=CRS.from_epsg(data['epsg'])
    if not crs.utm_zone:raise ValueError('Project UTM CRS required')
    original=Path(spec['path']);before=file_identity(original)
    if before!=spec['identity']:raise ValueError('Source changed;add the points again')
    from .runtime_paths import insitu_dir
    folder=insitu_dir(project)/('insitu-'+uuid.uuid4().hex);archive=folder/'source';archive.mkdir(parents=True)
    for source,digest in before.items():
        if cancelled():raise InterruptedError('Point import cancelled')
        dest=archive/Path(source).name;shutil.copy2(source,dest)
        if sha(dest)!=digest:raise ValueError('Point source changed while copying')
    copied=archive/original.name;spec={**spec,'path':str(copied),'identity':file_identity(copied)};source_crs,rows=load(spec);tide,datum=prepare(spec,cancelled,progress)
    to_geo=Transformer.from_crs(source_crs,4326,always_xy=True);to_utm=Transformer.from_crs(source_crs,crs,always_xy=True)
    datum={k:(v.replace('control-aligned','aligned').replace(' controls:',' points:') if isinstance(v,str) else v) for k,v in datum.items()}
    result=[];audit=[]
    for index,(ident,x,y,z,kind) in enumerate(rows):
        if cancelled():raise InterruptedError('Point import cancelled')
        entry=dict(source_index=index,source_id=ident,source_x=x,source_y=y,source_value=z,status='rejected',reason='invalid point or nonfinite values')
        try:
            if kind!='Point':raise ValueError('Point geometry required')
            x,y,z=map(float,(x,y,z))
            if not all(math.isfinite(v) for v in (x,y,z)):raise ValueError('Finite coordinates and height required')
            lon,lat=to_geo.transform(x,y);east,north=to_utm.transform(x,y)
            if not all(math.isfinite(v) for v in (lon,lat,east,north)) or not(-180<=lon<=180 and -90<=lat<=90):raise ValueError('Invalid transformed coordinates')
            signed=-abs(z) if spec['convention']=='auto_underwater' else -z if spec['convention']=='positive_depth' else z
            shift,quality=tide.shift_to_msl(spec['datum_code'],lon,lat) if tide else (0.0,{})
            entry.update(status='valid',reason='',source_height=signed,datum_shift_m=shift,height_m=signed+shift)
            result.append(dict(longitude=lon,latitude=lat,utm_easting=east,utm_northing=north,ortho_h=signed+shift,confidence=1.0,sample_weight=1.0,source_index=index,source_id=ident,source_value=z,source_height=signed,datum_shift_m=shift))
        except (ValueError,TypeError,OverflowError) as error:entry['reason']=str(error)
        audit.append(entry)
        if index%1000==0:progress(dict(percent=100*(index+1)/max(1,len(rows)),label='Preparing In-situ points'))
    if not result:raise ValueError('No valid survey points; inspect CRS, height field and vertical datum')
    if file_identity(original)!=before:raise ValueError('Original point source changed while reading')
    csv_path=folder/'points.csv'
    with csv_path.open('w',encoding='utf-8',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(result[0]));writer.writeheader();writer.writerows(result)
    with (folder/'Import_Audit.csv').open('w',encoding='utf-8',newline='') as stream:
        keys=sorted({k for row in audit for k in row});writer=csv.DictWriter(stream,fieldnames=keys);writer.writeheader();writer.writerows(audit)
    meta=dict(kind='insitu',schema=1,weight_policy='uniform1',source_identity=spec['identity'],original_identity=before,spec=spec,source_crs=source_crs.to_string(),project_crs=crs.to_string(),datum_conversion=datum,normalized_sha256=sha(csv_path),source_count=len(rows),valid_count=len(result),rejected_count=len(rows)-len(result),spatial_filter='none; all valid source points retained')
    provenance=folder/'insitu_provenance.json';write_json(provenance,meta);dataset=hashlib.sha256((sha(csv_path)+sha(provenance)).encode()).hexdigest()
    atl=dict(path=str(csv_path),source_kind='insitu',dataset_id=dataset,count=len(result),longitude=[v['longitude'] for v in result],latitude=[v['latitude'] for v in result],heights=[v['ortho_h'] for v in result],confidence=[1.0]*len(result),height_field='ortho_h',height_reference=datum.get('output_reference','EGM2008 geoid;signed elevation'),timestamps_utc=[None]*len(result),query_signature=signature(data['area'],data['epsg'],dataset),weight_policy='uniform1',request_threshold=None,provenance_path=str(provenance))
    write_json(folder/'status.json',dict(status='complete',kind='insitu',data=atl,source_identity=spec['identity'],datum_conversion=datum,rejected_count=meta['rejected_count']))
    return folder

def inspect(data,root):
    atl=data['atl'];source=Path(atl['path']).resolve();provenance=source.with_name('insitu_provenance.json')
    from .runtime_paths import is_insitu_path
    if not is_insitu_path(root,source) or not provenance.is_file():raise ValueError('In-situ snapshot outside project/missing')
    meta=json.loads(provenance.read_text(encoding='utf-8'))
    if meta.get('kind')!='insitu' or meta.get('weight_policy')!='uniform1' or sha(source)!=meta['normalized_sha256']:raise ValueError('In-situ source/weight receipt changed')
    for path,digest in meta['source_identity'].items():
        p=Path(path).resolve()
        if not p.is_relative_to(source.parent/'source') or sha(p)!=digest:raise ValueError('Archived In-situ source changed')
    dataset=hashlib.sha256((sha(source)+sha(provenance)).encode()).hexdigest()
    if dataset!=atl.get('dataset_id') or signature(data['area'],data['epsg'],dataset)!=atl.get('query_signature'):raise ValueError('Study area or In-situ dataset changed;review again')
    if CRS.from_user_input(meta['project_crs'])!=CRS.from_epsg(data['epsg']):raise ValueError('In-situ project CRS changed')
    if data.get('point_date_filter') is not None or data.get('filter_on'):raise ValueError('In-situ uses no date/confidence filter')
    return source,provenance,meta
