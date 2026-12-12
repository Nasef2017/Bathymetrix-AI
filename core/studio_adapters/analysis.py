"""Read-only validation and native-value profile analysis;no model fitting."""
from .runtime_paths import project_path
import csv,hashlib,json,math,uuid
from pathlib import Path
import numpy as np
from pyproj import Transformer,CRS
from .control_points import review,file_identity,load
from .spatial_correction import baseline,verify_snapshot,write_json

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def read(path):return json.loads(Path(path).read_text(encoding='utf-8'))
def checkpoint(cancelled):
    if cancelled():raise InterruptedError('Analysis cancelled')
def metrics(actual,predicted):
    y,p=np.asarray(actual,dtype=float),np.asarray(predicted,dtype=float)
    if y.shape!=p.shape or y.ndim!=1 or not np.isfinite(y).all() or not np.isfinite(p).all():raise ValueError('Finite aligned observations required')
    if not len(y):return dict(N=0,R2=None,RMSE=None,MAE=None,Bias=None,wMAPE=None)
    error=p-y;den=float(np.sum((y-y.mean())**2));total=float(np.sum(abs(y)))
    return dict(N=len(y),R2=float(1-np.sum(error**2)/den) if len(y)>=2 and den>0 else None,RMSE=float(np.sqrt(np.mean(error**2))),MAE=float(np.mean(abs(error))),Bias=float(np.mean(error)),wMAPE=float(100*np.sum(abs(error))/total) if total>0 else None)
def accepted_maps(project):
    project=Path(project).resolve();data=read(project/'project.json');run=Path((data.get('processing_result') or {}).get('run','')).resolve()
    status=read(run/'status.json');source=status['combined_raster'];snapshot=baseline(project,source,run)
    maps=[dict(name='Stage 3 · Global SDB',path=source,stage=3,sha256=sha(source))]
    result=((data.get('correction') or {}).get('result') or {})
    if result.get('accepted') and '6' not in data.get('reset_stale',{}):
        correction=Path(result['run']).resolve()
        from .runtime_paths import is_stage4_path
        if not is_stage4_path(project,correction):raise ValueError('Correction outside project')
        record=read(correction/'status.json');verify_snapshot(project,record['baseline'],record['controls'])
        if record.get('status')!='complete':raise ValueError('Correction incomplete')
        for item in record['artifacts']:
            if item['kind']=='corrected':
                if sha(item['path'])!=item['sha256']:raise ValueError('Corrected map changed')
                maps.append(dict(name='Stage 4 · Corrected SDB',path=item['path'],stage=4,sha256=item['sha256']))
    return data,maps,snapshot

def validate(project,spec,*,declared_independent=False,cancelled=lambda:False,progress=lambda e:None):
    project=Path(project).resolve();data,maps,snapshot=accepted_maps(project);audits=[]
    for i,item in enumerate(maps):
        checkpoint(cancelled);progress(dict(percent=5+25*i,label='Matching '+item['name']))
        audits.append(review(item['path'],spec,cancelled,lambda e:progress(dict(percent=e.get('percent'),label=e.get('phase','Datum model')))))
    sources={**spec['identity'],**{item['path']:item['sha256'] for item in maps}}
    bymap=[{row['id']:row for row in audit['rows']} for audit in audits];matches=[]
    for row in audits[0]['rows']:
        match={**row,'common_valid':all(table.get(row['id'],{}).get('status')=='valid' for table in bymap)}
        for item,table in zip(maps,bymap):
            pair=table[row['id']];prefix='stage'+str(item['stage']);match[prefix+'_status']=pair['status'];match[prefix+'_reason']=pair['reason'];match[prefix+'_prediction']=pair.get('map_height');match[prefix+'_error']=pair.get('map_height',0)-pair.get('control_height',0) if pair['status']=='valid' else None
        matches.append(match)
    common=[row for row in matches if row['common_valid']]
    measured={};individual={}
    for item,table in zip(maps,bymap):
        key='stage'+str(item['stage']);measured[key]=metrics([row['control_height'] for row in common],[row[key+'_prediction'] for row in common]);rows=[row for row in table.values() if row['status']=='valid'];individual[key]=metrics([row['control_height'] for row in rows],[row['map_height'] for row in rows])
    reuse=False;control_spec=((data.get('correction') or {}).get('inputs') or {}).get('controls')
    if control_spec and sorted(control_spec.get('identity',{}).values())==sorted(spec['identity'].values()):reuse=True
    atl=data.get('atl') or {}
    if atl.get('path') and Path(atl['path']).is_file() and sorted(file_identity(atl['path']).values())==sorted(spec['identity'].values()):reuse=True
    if atl.get('source_kind')=='insitu':
        provenance=read(Path(atl['path']).with_name('insitu_provenance.json'))
        if sorted(provenance.get('original_identity',{}).values())==sorted(spec['identity'].values()) or sorted(provenance.get('source_identity',{}).values())==sorted(spec['identity'].values()):reuse=True
    known={(round(float(x),7),round(float(y),7)) for x,y in zip(atl.get('longitude',[]),atl.get('latitude',[]))};overlap=sum((round(float(row['longitude']),7),round(float(row['latitude']),7)) in known for row in common)
    role='Calibration/training source reuse' if reuse else 'External comparison · location overlap needs review' if overlap else 'User-declared independent validation' if declared_independent else 'External comparison · independence not confirmed'
    if not common:raise ValueError('No common valid observations;inspect CRS,datum and map coverage')
    verify_snapshot(project,snapshot,spec)
    for path,digest in sources.items():
        if sha(path)!=digest:raise ValueError('Analysis source changed while reading: '+Path(path).name)
    from .runtime_paths import phase5_results_dir
    folder=phase5_results_dir(project);folder.mkdir(parents=True,exist_ok=True)
    from .runtime_paths import artifact_output_dir
    table_folder=artifact_output_dir(folder,'table');table_folder.mkdir(parents=True,exist_ok=True)
    with (table_folder/'Bathymetrix_AI_Validation_Matches.csv').open('w',encoding='utf-8',newline='') as stream:
        fields=sorted({key for row in matches for key in row});writer=csv.DictWriter(stream,fieldnames=fields);writer.writeheader();writer.writerows(matches)
    record=dict(schema=1,status='complete',kind='validation',role=role,independence={'declared':declared_independent,'source_reuse':reuse,'known_location_overlap_count':overlap,'location_overlap_is_not_proof_of_source_reuse':True},baseline=snapshot,source_hashes=sources,source_spec=spec,maps=maps,metrics=measured,individual_metrics=individual,common_count=len(common),total_count=len(matches),audits=[dict(counts=a['counts'],datum_conversion=a['datum_conversion'],conversion_summary=a.get('conversion_summary',{})) for a in audits],rows=matches,postfilters='none;read-only evaluation')
    progress(dict(percent=65,label='Rendering validation diagnostics'))
    from .analysis_plots import validation_plots,report_bundle,start_report_figures
    start_report_figures();record['context']=report_context(project)
    record['source_hashes'].update(record['context']['source_hashes']);record['charts']=validation_plots(folder,record,cancelled)
    attach_saved_quality(project,record,cancelled,progress)
    checkpoint(cancelled);report_bundle(folder,record);write_json(folder/'status.json',record);progress(dict(percent=100,label='Validation complete'));return folder

def processing_report(project,*,cancelled=lambda:False,progress=lambda e:None):
    from .runtime_paths import phase5_results_dir
    data,maps,snapshot=accepted_maps(project);folder=phase5_results_dir(project);folder.mkdir(parents=True,exist_ok=True)
    record=dict(schema=1,status='complete',kind='processing_report',role='Processing report · no external validation',maps=maps,metrics={},charts=[],rows=[],source_hashes={item['path']:item['sha256'] for item in maps},baseline=snapshot,summary={k:data.get(k) for k in ('year','sensor','months','epsg','filtering','threshold','point_date_filter','timing')})
    checkpoint(cancelled)
    from .analysis_plots import report_bundle,start_report_figures
    start_report_figures();record['context']=report_context(project);record['source_hashes'].update(record['context']['source_hashes'])
    attach_saved_quality(project,record,cancelled,progress)
    report_bundle(folder,record);write_json(folder/'status.json',record);progress(dict(percent=100,label='Processing report complete'));return folder

def report_context(project):
    import collections
    project=Path(project);data=read(project/'project.json');context={k:data.get(k) for k in ('year','sensor','months','epsg','area','filtering','use_water','use_osw','noaa','threshold','point_date_filter')};context['project_name']=project.name;context['point_source_label']='In-situ' if (data.get('atl') or {}).get('source_kind')=='insitu' else 'ICESat-2'
    context['correction_state']='accepted' if ((data.get('correction') or {}).get('result') or {}).get('accepted') else 'not accepted'
    context['correction_summary']=((data.get('correction') or {}).get('review') or {}).get('audit',{}).get('conversion_summary',{})
    context['timing']=read(project/'process-timings.json') if (project/'process-timings.json').is_file() else {};context['months_detail']=[];context['source_hashes']={}
    run=Path((data.get('processing_result') or {}).get('run',''))
    if not (run/'status.json').is_file():return context
    status=read(run/'status.json');context['filtering']=status.get('filtering') or context.get('filtering');context['source_hashes'][str(run/'status.json')]=sha(run/'status.json')
    prepared=None
    if (run/'prepared-inputs.json').is_file():
        receipt=read(run/'prepared-inputs.json');prepared=Path(receipt['folder'])
        if sha(prepared/'status.json')!=receipt['status_sha256']:raise ValueError('Quality receipt changed')
    for output in status.get('outputs',[]):
        stamp=output['image_id'].split(':')[0];row={'month':stamp,'winner':output['winner']}
        if output.get('search_folder'):
            search=Path(output['search_folder']);info=read(search/'search.json');bench=search/info['benchmark_folder'];b=read(bench/'benchmark.json');row.update(ranking=b.get('ranking',{}).get('ranked',[]),selection=b.get('feature_selection'),development_count=len(b.get('development_indices',[])),test_count=len(b.get('evaluation_indices',[])),failures=b.get('failures',{}))
            for source in (search/'search.json',bench/'benchmark.json'):context['source_hashes'][str(source)]=sha(source)
        if prepared:
            meta=read(prepared/('month-'+stamp[-2:]+'.npz.json'));source=prepared/meta['point_quality_file']
            if sha(source)!=meta['point_quality_sha256']:raise ValueError('Quality CSV changed')
            with source.open(encoding='utf-8',newline='') as f:reasons=collections.Counter(r['reason'] for r in csv.DictReader(f))
            row.update(accepted_count=meta['accepted_count'],eligible_count=meta['eligible_count'],source_count=meta['source_count'],point_quality_policy=meta.get('point_quality_policy'),qc_reasons=dict(reasons));context['source_hashes'][str(source)]=sha(source)
        context['months_detail'].append(row)
    correction=(data.get('correction') or {}).get('result') or (data.get('correction') or {}).get('candidate')
    if correction and (Path(correction['run'])/'status.json').is_file():
        path=Path(correction['run'])/'status.json';c=read(path);context['correction']={k:c.get(k) for k in ('offset_m','valid_points','total_points','mean_shift','spatial','datum_conversion','conversion_summary','postfilters')};context['source_hashes'][str(path)]=sha(path)
    return context

def quality(project,*,point_rows=None,reference_review=False,cancelled=lambda:False,progress=lambda e:None):
    project=Path(project);data=read(project/'project.json')
    from . import view_cache
    cache_key=view_cache.identity(data,dict(points=point_rows,reference_review=reference_review),'quality')
    cached=view_cache.load(project,'quality',cache_key,cancelled)
    if cached is not None:progress(dict(percent=100,label='Reusing verified Quality plots'));return cached
    folder=project_path(project, 'cache/quality-views')/('quality-'+uuid.uuid4().hex);folder.mkdir(parents=True);record=dict(status='complete',kind='quality',charts=[],rows=[],source_hashes={})
    from .analysis_plots import quality_plots,model_plots,confidence_plot
    run=Path((data.get('processing_result') or {}).get('run',''))
    receipt=run/'prepared-inputs.json'
    if reference_review:
        from .reference_quality import build
        build(project,folder,data,point_rows or [],record,cancelled,progress)
        warnings=record.get('notes',[])[1:]
        if warnings:record['review_summary']+=' '+ ' | '.join(warnings[:2])+(' | More monthly details are recorded in the review notes.' if len(warnings)>2 else '')
    if not reference_review and receipt.is_file() and '5' not in data.get('reset_stale',{}):
        receipt_record=read(receipt);prepared=Path(receipt_record['folder']);prepared_status=read(prepared/'status.json')
        if sha(prepared/'status.json')!=receipt_record['status_sha256']:raise ValueError('Prepared quality status changed')
        from .point_filter_policy import policy as point_policy
        if prepared_status.get('point_quality_policy','v8-huber-variance-3sigma-100trials-v1')!=point_policy(data):raise ValueError('Point filter changed;recalculate Quality plots from the Reference points step.')
        for number,name in enumerate(prepared_status['matrices']):
            checkpoint(cancelled);meta=read(prepared/name);source=prepared/meta['point_quality_file']
            if sha(source)!=meta['point_quality_sha256']:raise ValueError('Quality CSV changed')
            with source.open(encoding='utf-8',newline='') as stream:rows=list(csv.DictReader(stream))
            record['source_hashes'][str(source)]=sha(source);progress(dict(percent=10+50*(number+1)/len(prepared_status['matrices']),label='Monthly point quality '+meta.get('image_id',name)))
            if meta.get('point_quality_policy')=='no-huber-point-filter-v1':record.setdefault('notes',[]).append(meta.get('image_id',name)+': B2/B3 point filter Off; no Huber fit or envelope computed.')
            else:record['charts']+=quality_plots(folder,rows,meta.get('image_id',name),cancelled)
        record['source_hashes'][str(prepared/'status.json')]=sha(prepared/'status.json')
        if Path(prepared_status['point_source']).is_file():record['source_hashes'][prepared_status['point_source']]=sha(prepared_status['point_source'])
        record['charts']+=model_plots(folder,read(run/'status.json'),cancelled,record['source_hashes'],population='In-situ test' if (data.get('atl') or {}).get('source_kind')=='insitu' else 'ICESat test')
    if point_rows is not None and point_rows:
        from .point_diagnostics import points
        record['charts']+=points(project,folder,point_rows,cancelled);record['rows']=point_rows
        if (data.get('atl') or {}).get('path'):record['source_hashes'][data['atl']['path']]=sha(data['atl']['path'])
    if not record['charts']:raise ValueError('No computed quality diagnostics yet. Accept points or run monthly preparation first.')
    checkpoint(cancelled);write_json(folder/'status.json',record);view_cache.store(project,'quality',cache_key,folder,record,cancelled);progress(dict(percent=100,label='Quality views ready'));return folder

def attach_saved_quality(project,record,cancelled,progress):
    data=read(Path(project)/'project.json');run=Path((data.get('processing_result') or {}).get('run',''))
    if not (run/'prepared-inputs.json').is_file():return
    folder=quality(project,cancelled=cancelled,progress=progress);diagnostics=read(folder/'status.json');record['charts']+=diagnostics['charts'];record['source_hashes'].update(diagnostics['source_hashes'])

def sample_profile(project,payload,*,cancelled=lambda:False,progress=lambda e:None):
    import rasterio
    from shapely.geometry import LineString,Point,shape
    project=Path(project);epsg=int(payload['epsg']);crs=CRS.from_epsg(epsg)
    if not crs.is_projected or not crs.utm_zone:raise ValueError('Profile requires the project UTM CRS')
    transformer=Transformer.from_crs(4326,crs,always_xy=True);inverse=Transformer.from_crs(crs,4326,always_xy=True)
    line=LineString([transformer.transform(*point) for point in payload['coordinates']]);offset=float(payload.get('offset',5))
    if not line.is_valid or line.length<=0 or not math.isfinite(offset) or offset<0:raise ValueError('Valid nonzero line and nonnegative corridor offset required')
    sources=payload['sources'];step=payload.get('step');native=[]
    for source in sources:
        if source['kind']=='raster':
            with rasterio.open(source['path']) as src:
                if src.crs and CRS.from_user_input(src.crs).is_projected:native.append(min(abs(src.res[0]),abs(src.res[1])))
    step=float(step or min(native or [10]))
    if not math.isfinite(step) or step<=0:raise ValueError('Profile sample spacing must be positive')
    distances=np.append(np.arange(0,line.length,step),line.length);xy=[line.interpolate(float(d)).coords[0] for d in distances];curves=[];hashes={}
    for index,source in enumerate(sources):
        checkpoint(cancelled);progress(dict(percent=10+65*index/max(1,len(sources)),label='Profile '+source['label']))
        hashes.update(source.get('identity',{}))
        base=dict(id=source['id'],label=source['label'],kind=source['kind'],unit=source.get('unit','m'),reference=source.get('reference','Unverified'),x=[],y=[],records=[])
        if source['kind']=='raster':
            path=Path(source['path']);hashes[str(path)]=sha(path)
            with rasterio.open(path) as src:
                if not src.crs:raise ValueError('Profile raster CRS missing')
                band=int(source.get('band',1));tx=Transformer.from_crs(crs,src.crs,always_xy=True);coords=[tx.transform(*p) for p in xy]
                values=[]
                for number,(coordinate,value) in enumerate(zip(coords,src.sample(coords,indexes=band,masked=True))):
                    if number%1024==0:checkpoint(cancelled)
                    z=value[0];inside=src.bounds.left<=coordinate[0]<src.bounds.right and src.bounds.bottom<coordinate[1]<=src.bounds.top;values.append(None if not inside or np.ma.is_masked(z) or not np.isfinite(z) else float(z))
                quantity=src.tags().get('target_quantity','native_band');unit=src.units[band-1] or source.get('unit','native')
                if quantity.endswith('height_m'):unit='m'
                base.update(x=distances.tolist(),y=values,quantity=quantity,unit=unit,reference=src.tags().get('vertical_reference',source.get('reference','Unverified')),records=[{'chainage_m':float(d),'longitude':inverse.transform(*pt)[0],'latitude':inverse.transform(*pt)[1],'height':value,'pixel_band':band,'source':str(path)} for d,pt,value in zip(distances,xy,values)])
        elif source['kind']=='points':
            included=0;outside=0
            for row in source.get('rows',[]):
                checkpoint(cancelled)
                try:
                    px,py=transformer.transform(float(row['longitude']),float(row['latitude']));z=float(row['height'])
                    if not np.isfinite([px,py,z]).all():continue
                    position=Point(px,py)
                except (ValueError,TypeError,KeyError):continue
                if not math.isfinite(z) or not math.isfinite(position.x) or not math.isfinite(position.y):continue
                lateral=float(line.distance(position))
                if lateral>offset:outside+=1;continue
                along=float(line.project(position));base['x'].append(along);base['y'].append(z);base['records'].append({**row,'chainage_m':along,'lateral_offset_m':lateral});included+=1
            order=np.argsort(base['x']);base['x']=[base['x'][i] for i in order];base['y']=[base['y'][i] for i in order];base['records']=[base['records'][i] for i in order];base.update(included=included,outside=outside)
        elif source['kind']=='polygon':
            from shapely.ops import transform
            geometry=transform(transformer.transform,shape(source['geometry']));cross=line.intersection(geometry);pieces=list(cross.geoms) if hasattr(cross,'geoms') else [cross];intervals=[]
            for piece in pieces:
                if piece.geom_type=='LineString' and piece.length>0:
                    a=float(line.project(Point(piece.coords[0])));b=float(line.project(Point(piece.coords[-1])));intervals.append([min(a,b),max(a,b)])
            xx=[];yy=[]
            for a,b in sorted(intervals):xx.extend([a,a,b,b]);yy.extend([None,1,1,None])
            base.update(x=xx,y=yy,unit='coverage',quantity='categorical_coverage',reference='polygon coverage',intervals=intervals)
        else:continue
        curves.append(base)
    for path,digest in hashes.items():
        if sha(path)!=digest:raise ValueError('Profile source changed while sampling')
    folder=project_path(project, 'derived/profiles')/('profile-'+uuid.uuid4().hex);folder.mkdir(parents=True)
    record=dict(status='complete',kind='profile',epsg=epsg,coordinates=payload['coordinates'],offset=offset,full_width=2*offset,step=step,length_m=float(line.length),series=curves,source_hashes=hashes,sampling='native containing pixel;NoData gaps;discrete original points',styles=payload.get('styles',{}))
    with (folder/'Bathymetrix_AI_Profile_Data.csv').open('w',encoding='utf-8',newline='') as stream:
        writer=csv.writer(stream);writer.writerow(['Generated by Bathymetrix-AI Studio','Series','Distance_m','Value','Unit','Reference','Point_metadata'])
        for curve in curves:
            for i,(x,y) in enumerate(zip(curve['x'],curve['y'])):writer.writerow(['Bathymetrix-AI Studio',curve['label'],x,y,curve['unit'],curve['reference'],json.dumps(curve['records'][i]) if curve['records'] else ''])
    from .analysis_plots import profile_plots
    record['charts']=profile_plots(folder,record);checkpoint(cancelled);write_json(folder/'status.json',record);progress(dict(percent=100,label='Profile complete'));return folder
