from .runtime_paths import (
    export_allowed,
    workspace,
    water_clarity_dir,
    icesat_dir,
    insitu_dir,
    aggregated_results_dir,
    phase4_results_dir,
    phase5_results_dir,
    is_validation_path,
)
"""Readable five-phase result packages;never moves project data or exposes plot sidecars."""
from pathlib import Path
import csv,hashlib,json,os,re,uuid
from .runtime_paths import PHASE_NAMES, report_output_dir, artifact_output_dir, layout_version
PHASES=PHASE_NAMES
MATERIALS='00_Materials'
def digest(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda:f.read(4*1024*1024),b''):h.update(block)
    return h.hexdigest()
def load(path):return json.loads(Path(path).read_text(encoding='utf-8'))
def safe(value):return re.sub('[^A-Za-z0-9_.-]+','_',str(value)).strip('._') or 'Data'

def export_results(project,folder,target,record=None,log=lambda text:None,cancelled=lambda:False,*,through_step=8,data=None,notes=None,quality=None,review_rows=None):
    project=Path(project).resolve();folder=Path(folder).resolve() if folder else None;target=Path(target).resolve()
    if not export_allowed(target):raise ValueError('Choose an output folder on E:')
    if target.exists():raise ValueError('Output folder already exists;choose another destination')
    if folder and not is_validation_path(project,folder):raise ValueError('Report outside project')
    from .export_scope import snapshot,month_details
    notes=list(notes or []);original=data if data is not None else load(project/'project.json');data=snapshot(project,original,through_step,notes)
    record=dict(record or {})
    correction_allowed=((data.get('correction') or {}).get('result') or {}).get('accepted',False)
    if (any(v.get('stage')==4 for v in record.get('maps',[])) and not correction_allowed) or through_step<8 or record.get('presentation',{}).get('paper')!='A4' or not data.get('processing_result'):
        if record:notes.append('Saved validation/report not included: outside this export scope or older layout. Existing maps remain exportable.')
        record={};folder=None
    tasks={};tables={};manifest=[];polygons=[];features=[];process_log=(project/'process.log').read_text(encoding='utf-8') if (project/'process.log').is_file() else None
    for name in ('maps','charts'):record[name]=list(record.get(name,[]))
    if through_step<7 or not ((data.get('correction') or {}).get('result') or {}).get('accepted'):record['maps']=[v for v in record['maps'] if v['stage']!=4]

    def source_path(value):
        p=Path(value);return p.resolve() if p.is_absolute() else (project/p).resolve()
    def add(value,relative,expected=None):
        source=source_path(value);relative=Path(relative)
        if relative.is_absolute() or '..' in relative.parts:raise ValueError('Unexpected export path')
        if not source.is_file():raise ValueError('Export source missing: '+source.name)
        entry=(source,expected or digest(source))
        if relative in tasks and tasks[relative]!=entry:raise ValueError('Ambiguous export filename: '+str(relative))
        tasks[relative]=entry
    if data.get('noaa'):
        noaa=data['noaa'];rows=noaa.get('months',[])
        tables[Path(PHASES[0])/'Water_Clarity'/'Monthly_Kd490.csv']=(['Month','Mean Kd490 (m-1)','Rank','Coverage (%)','Selected'],[[v['month'],v.get('kd_mean'),v.get('rank'),v.get('coverage_percent'),v['month'] in data.get('months',[])] for v in rows])
        from .noaa import contributing_features
        for v in rows:features.extend(contributing_features(noaa,v['month']))
        tables[Path(PHASES[0])/'Water_Clarity'/'Contributing_Cells.csv']=(['Month','Latitude','Longitude','Kd490 (m-1)','ROI overlap (m2)'],[[v['month'],c['latitude'],c['longitude'],c['kd_490'],c['overlap_area_m2']] for v in rows for c in v.get('contributing_cells',[])])
    for value in data.get('files',[]):
        path=source_path(value)
        if path.suffix.lower() in ('.tif','.tiff','.jp2','.xml','.safe'):
            if path.is_file():add(path,Path(MATERIALS)/'Imagery'/safe(path.parent.name)/safe(path.name))
            else:notes.append('Downloaded imagery missing: '+path.name)
    for item in data.get('composites',[]):
        if not item.get('use',True):continue
        month=safe(str(item.get('year',data.get('year','Year')))+'-'+str(item['month']).zfill(2));base=Path(PHASES[0])/'Monthly_Composites'/month;mapping=[];paths={}
        for band,asset in (item.get('spectral') or {}).get('bands',{}).items():
            source=source_path(asset['path'])
            if str(source) not in paths:
                relative=base/('Monthly_RGB.tif' if source==source_path(item['path']) else safe(source.name));add(source,relative,asset.get('sha256'));paths[str(source)]=relative
            mapping.append([band,Path(paths[str(source)]).name,asset.get('index',1)])
        if str(source_path(item['path'])) not in paths:add(item['path'],base/'Monthly_RGB.tif',item.get('sha256'))
        for band,asset in (item.get('spectral') or {}).get('quality',{}).items():add(asset['path'],base/('Quality_'+safe(band)+'.tif'),asset.get('sha256'))
        if item.get('counts_path'):add(item['counts_path'],base/'Valid_Observations.tif',item.get('counts_sha256'))
        if mapping:tables[base/'Band_Map.csv']=(['Band','File','Band index'],mapping)
        lineage=item.get('lineage') or []
        tables[base/'Composite_Info.csv']=(['Month','Year','Review accepted','Source scenes','Sensor'],[[item['month'],item.get('year',data.get('year')),bool(data.get('reviewed')),item.get('source_count',len(lineage) or 'Unknown'),item.get('sensor',(item.get('settings') or {}).get('sensor',data.get('sensor','Unknown')))]])
        if lineage:tables[base/'Source_Scenes.csv']=(['Scene ID','Provider','Acquired (UTC)','Scene cloud (%)'],[[v.get('id'),v.get('provider'),v.get('acquired'),v.get('scene_cloud_percent')] for v in lineage])
    atl=data.get('atl') or {};local=atl.get('source_kind')=='insitu';point_label='In-situ' if local else 'ICESat-2';point_folder='InSitu' if local else 'ICESat-2'
    if atl.get('path'):
        if local:
            from .in_situ import inspect
            inspect(data,project)
            with source_path(atl['path']).open(encoding='utf-8-sig',newline='') as stream:
                reader=csv.DictReader(stream);fields=[k for k in reader.fieldnames if k!='confidence'];raw=list(reader)
            tables[Path(MATERIALS)/point_folder/'InSitu_Source.csv']=(fields,[[row.get(k) for k in fields] for row in raw])
            provenance=load(source_path(atl['path']).with_name('insitu_provenance.json'))
            for path,expected in provenance['source_identity'].items():add(path,Path(MATERIALS)/point_folder/'Original_Source'/Path(path).name,expected)
            add(source_path(atl['path']).with_name('Import_Audit.csv'),Path(MATERIALS)/point_folder/'Import_Audit.csv')
        else:add(atl['path'],Path(MATERIALS)/point_folder/'ATL24_Source_All_Returned.csv')
    if atl.get('path') and review_rows is not None:
        selected=set(review_rows)
        with source_path(atl['path']).open(encoding='utf-8-sig',newline='') as stream:
            reader=csv.DictReader(stream);headers=[k for k in (reader.fieldnames or []) if not(local and k=='confidence')];rows=[[i]+[row.get(k) for k in headers] for i,row in enumerate(reader) if i in selected]
        tables[Path(MATERIALS)/point_folder/('InSitu_Reviewed.csv' if local else 'ATL24_Reviewed.csv')]=(['Source row index']+headers,rows)
        tables[Path(MATERIALS)/point_folder/'Review_Status.csv']=(['Accepted','Minimum confidence','Start','End','Reviewed points'],[[bool(data.get('points_approved')),data.get('threshold'),(data.get('point_date_filter') or {}).get('start'),(data.get('point_date_filter') or {}).get('end'),len(rows)]])
    water=data.get('water') or {}
    if data.get('use_water') and water.get('accepted') and water.get('polygon_path'):
        polygons.append(('Water_Mask',source_path(water['polygon_path']),water.get('polygon_sha256')))
        selected=next((v for v in water.get('candidates',[]) if str(v.get('id'))==str(water.get('selected_id'))),{})
        if selected.get('mask_path'):add(selected['mask_path'],Path(PHASES[0])/'Water_Mask'/'Water_Mask.tif',selected.get('mask_sha256'))
    osw=data.get('osw') or {}
    if data.get('use_osw') and osw.get('accepted') and osw.get('run'):
        from .engine import workflow
        review=workflow.review(osw['run'])
        if review.get('polygon_path'):polygons.append(('OSW',source_path(review['polygon_path']),review.get('polygon_sha256')))
    run=source_path((data.get('processing_result') or {}).get('run',''))
    if data.get('processing_result') and (run/'status.json').is_file():
        status=load(run/'status.json')
        if not any(v['stage']==3 for v in record['maps']):record['maps'].append(dict(path=status['combined_raster'],stage=3,sha256=digest(status['combined_raster'])))
        if not record.get('context'):record['context']={'months_detail':month_details(run)}
        for output in status.get('outputs',[]):
            month=safe(output['image_id'].split(':')[0]);scene='Scene_'+str(status['outputs'].index(output)+1).zfill(2)+'_'+month;base=Path(PHASES[2])/scene
            for key,name in [('raw_raster','SDB_Raw.tif'),('filtered_raster','SDB_Filtered.tif')]:
                if output.get(key):add(output[key],base/name)
        receipt=run/'prepared-inputs.json'
        if receipt.is_file():
            info=load(receipt);prepared=Path(info['folder'])
            if digest(prepared/'status.json')!=info['status_sha256']:raise ValueError('Prepared data receipt changed')
            for name in load(prepared/'status.json')['matrices']:
                meta=load(prepared/name);month=safe(meta['image_id'].split(':')[0]);qc=prepared/meta['point_quality_file']
                if local:
                    if digest(qc)!=meta['point_quality_sha256']:raise ValueError('Point quality source changed')
                    record.setdefault('source_hashes',{})[str(qc)]=meta['point_quality_sha256']
                    with qc.open(encoding='utf-8-sig',newline='') as stream:reader=csv.DictReader(stream);fields=list(reader.fieldnames);rows=list(reader)
                    tables[Path(PHASES[1])/month/'InSitu_Point_Quality.csv']=([('sample_weight' if k=='confidence' else k) for k in fields],[[row.get(k) for k in fields] for row in rows])
                else:add(qc,Path(PHASES[1])/month/'ICESat_Point_Quality.csv',meta['point_quality_sha256'])
    correction=((data.get('correction') or {}).get('result') or {})
    if correction.get('accepted') and not any(v['stage']==4 for v in record['maps']):
        for item in load(source_path(correction['run'])/'status.json')['artifacts']:
            if item['kind']=='corrected':record['maps'].append(dict(path=item['path'],stage=4,sha256=item['sha256']))
    if quality:
        record['source_hashes']={**record.get('source_hashes',{}),**quality.get('source_hashes',{})}
        for chart in quality.get('charts',[]):
            group=chart.get('group','')
            if (through_step>=6 and group.startswith(('Models ','Huber '))) or (through_step>=4 and group in ('ICESat-2','Point quality','ICESat-2 review','Reference points') or through_step>=7 and group=='Correction diagnostics'):
                if not any(c['path']==chart['path'] for c in record['charts']):record['charts'].append(chart)
    for item in record.get('maps',[]):
        add(item['path'],(Path(PHASES[2])/'Aggregated_Results' if item['stage']==3 else Path(PHASES[3]))/('Global_SDB.tif' if item['stage']==3 else 'Corrected_SDB.tif'),item['sha256'])
        if item['stage']==4:
            parent=source_path(item['path']).parent
            if (parent/'status.json').is_file():
                for artifact in load(parent/'status.json')['artifacts']:
                    if artifact['kind']!='corrected':add(artifact['path'],Path(PHASES[3])/safe(Path(artifact['path']).name),artifact['sha256'])
    for chart in record.get('charts',[]):
        group=chart.get('group','');name=Path(chart['path']).name
        if group.startswith('Huber '):base=Path(PHASES[1])/safe(group.removeprefix('Huber '))
        elif group.startswith('Models '):base=Path(PHASES[2])/safe(group.removeprefix('Models '))/'Model_Comparison'
        elif group in ('Reference points','ICESat-2'):base=Path(PHASES[1])/'Reference_Points'
        elif group=='Correction diagnostics':base=Path(PHASES[3])/'Figures'
        else:base=Path(PHASES[4])/'Figures'
        add(chart['path'],base/name,chart['sha256'])
    if folder:
        add(report_output_dir(folder)/('Bathymetrix_AI_Report.pdf' if (report_output_dir(folder)/'Bathymetrix_AI_Report.pdf').is_file() else 'DepthOrbit_Report.pdf'),Path(PHASES[4])/'Reports'/'Bathymetrix_AI_Report.pdf')
        for source in artifact_output_dir(folder,'table').glob('*.csv'):add(source,Path(PHASES[4])/'Tables'/source.name)
    for month in (record.get('context') or {}).get('months_detail',[]):
        base=Path(PHASES[2])/safe(month['month'])/'Model_Comparison';ranking=month.get('ranking',[])
        if ranking:tables[base/'All_Algorithms_Benchmark.csv']=(['Rank','Model','R2','RMSE (m)','MAE (m)','Bias (m)','wMAPE (%)','Score','Wins','Rounds'],[[i+1,row['model']]+[row['metrics'].get(k) for k in ('R2','RMSE','MAE','Bias','wMAPE')]+[row['baseline_score'],row['wins'],row['rounds']] for i,row in enumerate(ranking)])
        selection=month.get('selection') or {};names=selection.get('names',[]);scores=selection.get('correlations',[])
        if names and len(names)==len(scores):tables[base/'Feature_Selection.csv']=(['Feature','Correlation','Absolute correlation','Threshold','Selected'],[[name,score,abs(score),selection.get('threshold'),i in selection.get('indices',[])] for i,(name,score) in enumerate(zip(names,scores))])
    if any(v.get('stage')==4 for v in record.get('maps',[])):
        rows=(((data.get('correction') or {}).get('review') or {}).get('audit') or {}).get('rows',[])
        if rows:
            fields=['id','status','reason','source_value','source_height','source_datum','datum_shift_m','control_height','target_datum','map_height','residual_m'];tables[Path(PHASES[3])/'Control_Point_Review.csv']=(fields,[[row.get(key) for key in fields] for row in rows])
    metrics=record.get('metrics',{})
    if metrics:tables[Path(PHASES[4])/'Tables'/'Accuracy_Metrics.csv']=(['Map','N Truth','R2','RMSE (m)','MAE (m)','Bias (m)','wMAPE (%)'],[[name]+[m.get(k) for k in ('N','R2','RMSE','MAE','Bias','wMAPE')] for name,m in metrics.items()])
    from ...qgis_interface.studio.export_summary import duration
    timing=load(project/'process-timings.json') if (project/'process-timings.json').is_file() else {}
    operations=[v for v in timing.get('operations',[]) if int(v.get('step',0))<=through_step and not v.get('reset_ids')]
    tables[Path(PHASES[4])/'Tables'/'Process_Timing.csv']=(['Step','Operation','Status','Duration (mm:ss)','Seconds'],[[v.get('step'),v.get('operation'),v.get('status'),duration(v.get('duration_seconds')),v.get('duration_seconds')] for v in operations])

    # Only completed and source-verified results are published;sidecars stay internal.
    for path,expected in record.get('source_hashes',{}).items():
        if digest(path)!=expected:raise ValueError('Report source changed;calculate again')
    staging=target.with_name('.'+target.name+'-incomplete-'+uuid.uuid4().hex[:8]);staging.mkdir()
    for phase in (MATERIALS,)+PHASES:(staging/phase).mkdir()
    (staging/PHASES[4]/'Reports').mkdir()
    (staging/MATERIALS/'Study_Area').mkdir()
    total=sum(source.stat().st_size for source,expected in tasks.values());done=0
    for relative,(source,expected) in tasks.items():
        if cancelled():raise InterruptedError('Export cancelled;project sources preserved')
        destination=staging/relative;destination.parent.mkdir(parents=True,exist_ok=True);h=hashlib.sha256();log('Exporting '+str(relative).replace('\\','/'))
        with source.open('rb') as inp,destination.open('xb') as out:
            while True:
                if cancelled():raise InterruptedError('Export cancelled;project sources preserved')
                block=inp.read(4*1024*1024)
                if not block:break
                out.write(block);h.update(block);done+=len(block)
                if hasattr(log,'progress'):log.progress({'percent':100*done/max(1,total),'label':'Exporting '+source.name})
        if h.hexdigest()!=expected:raise ValueError('Export source changed: '+source.name)
        manifest.append([str(relative).replace('\\','/'),h.hexdigest()])
    for relative,(headers,rows) in tables.items():
        destination=staging/relative;destination.parent.mkdir(parents=True,exist_ok=True)
        with destination.open('w',encoding='utf-8-sig',newline='') as f:
            writer=csv.writer(f);writer.writerow(headers);writer.writerows(rows)
    validation='External validation: Not performed' if not record.get('metrics') else 'Validation comparison: '+record.get('role','Calculated; see report')
    stages=['Study area','NOAA water clarity','Imagery and monthly composites',point_label+' review','Water Mask and OSW','Global SDB','Spatial correction','Reports and validation']
    notes += ['Monthly composites: '+('review accepted' if data.get('reviewed') else 'not accepted'), point_label+' selection: '+('accepted' if data.get('points_approved') else 'not accepted'), 'Water Mask: '+('accepted and enabled' if data.get('use_water') and (data.get('water') or {}).get('accepted') else 'not included'), 'OSW: '+('accepted and enabled' if data.get('use_osw') and (data.get('osw') or {}).get('accepted') else 'not included')]
    outcome=['Study boundary: exported as a GeoPackage.', 'NOAA monthly ranking: '+('included' if data.get('noaa') else 'not included'), 'Monthly composites: '+str(sum(v.get('use',True) for v in data.get('composites',[]))), point_label+' source: '+('included; reviewed selection is labeled separately' if atl.get('path') else 'not included'), 'Global SDB: '+('included' if any(v.get('stage')==3 for v in record['maps']) else 'not included'), 'Spatial correction: '+('accepted corrected map included' if any(v.get('stage')==4 for v in record['maps']) else 'not included')]
    for month in (record.get('context') or {}).get('months_detail',[]):outcome.append(str(month['month'])+' | Selected model: '+str(month.get('winner','Not recorded')))
    sections=[('Export scope',[project.name,'Results through step '+str(through_step)+' | '+stages[through_step-1],validation,'Year: '+str(data.get('year','Unknown'))+' | Sensor: '+str(data.get('sensor','Unknown'))+' | UTM EPSG:'+str(data.get('epsg','Unknown'))]),('Available results',outcome),('Recorded execution time',['Cumulative work through export step: '+duration(sum(v.get('duration_seconds',0) for v in operations) if operations else None),timing.get('coverage','Earlier/unrecorded work is unknown. Export time is not included.'),'Project_Process_Log.txt contains the project history, including any work after this export scope.']+['Step '+str(v.get('step'))+' | '+str(v.get('operation'))+' | '+str(v.get('status'))+' | '+duration(v.get('duration_seconds')) for v in operations]),('Status and limitations',notes or ['Only existing completed outputs are included. No fitting, correction or validation was calculated by export.'])]
    if process_log is not None:(staging/PHASES[4]/'Reports'/'Project_Process_Log.txt').write_text(process_log,encoding='utf-8')
    if not folder:
        from ...qgis_interface.studio.export_summary import write_summary
        write_summary(staging/PHASES[4]/'Reports'/'Bathymetrix_AI_Report.pdf','Project results',sections,cancelled)
    (staging/PHASES[4]/'Reports'/'Export_Summary.txt').write_text('Generated by Bathymetrix-AI Studio\n\n'+'\n\n'.join(name+'\n'+'\n'.join(lines) for name,lines in sections),encoding='utf-8')
    # One GIS-friendly file per boundary group,not per-plot metadata sidecars.
    if data.get('area') or polygons or features:
        import geopandas as gpd
        from shapely.geometry import shape
        if data.get('area'):gpd.GeoDataFrame({'Name':['Study area']},geometry=[shape(data['area'])],crs=4326).to_file(staging/MATERIALS/'Study_Area'/'Study_Area.gpkg',driver='GPKG',index=False)
        if features:gpd.GeoDataFrame.from_features(features,crs=4326).to_file(staging/PHASES[0]/'Water_Clarity'/'Contributing_Cells.gpkg',driver='GPKG',index=False)
        for name,source,expected in polygons:
            if expected and digest(source)!=expected:raise ValueError('Accepted polygon changed')
            polygon_dir=staging/PHASES[0]/('OSW' if name=='OSW' else 'Water_Mask');polygon_dir.mkdir(parents=True,exist_ok=True)
            gpd.read_file(source).to_file(polygon_dir/(name+'.gpkg'),driver='GPKG',index=False)
    guide='''# Bathymetrix-AI Studio results

Bathymetrix-AI Studio results are organized into five workflow phases. Contents are limited to the open workflow step at export time. Empty phases mean no included output. Read Export_Summary.txt for scope, acceptance, missing/stale outputs and recorded time. External validation is optional; its absence does not block native map export.

00_Materials:original imagery and reference survey/ICESat-2 inputs.
1. Phase_01_Preprocessing:NOAA water clarity,monthly composites,study preparation and accepted Water/OSW boundaries. In-situ training weights are 1. Reviewed point selection is separately labeled. The source CSV is not a claim that every point was retained.
2. Phase_02_Filtering:monthly point-quality tables and Huber diagnostic PNG figures.
3. Phase_03_Initial_Modeling:Global_SDB.tif,monthly raw/filtered maps,model comparison and feature-selection PNG figures.
4. Phase_04_Adaptive_Refinement:accepted Corrected_SDB.tif and additive correction surfaces. Empty if no accepted correction is included.
5. Phase_05_Scientific_Validation:the existing current A4 scientific report when available,otherwise an A4 export summary;validation PNG figures only when already calculated,current and in scope;CSV tables/checksums.

Figures are PNG only. Interactive metadata and vectors remain internal to the original Bathymetrix-AI Studio project. No source/cache/project files were moved. This is a readable results package,not a replacement project database. The original working project retains acquisition files,checkpoints and provenance. Existing outputs are never overwritten.

Generated by Bathymetrix-AI Studio
'''
    (staging/'README.md').write_text(guide,encoding='utf-8')
    manifest=[[p.relative_to(staging).as_posix(),digest(p)] for p in sorted(staging.rglob('*')) if p.is_file()]
    (staging/PHASES[4]/'Tables').mkdir(exist_ok=True)
    with (staging/PHASES[4]/'Tables'/'Export_Checksums.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f);writer.writerow(['File','SHA256']);writer.writerows(manifest)

    for path,expected in record.get('source_hashes',{}).items():
        if digest(path)!=expected:raise ValueError('Report source changed during export')
    if cancelled():raise InterruptedError('Export cancelled;project sources preserved')
    if staging.parent.resolve()!=target.parent.resolve():raise ValueError('Unexpected output parent')
    os.rename(staging,target);return str(target)


def finalize_project_results(project,folder,record=None,log=lambda text:None,cancelled=lambda:False,*,through_step=8,data=None,notes=None,quality=None,review_rows=None):
    """Organize and write final report/tables/figures directly inside the single project folder (zero duplicate media copying)."""
    import shutil
    project=Path(project).resolve();folder=Path(folder).resolve() if folder else None
    if folder and not is_validation_path(project,folder):raise ValueError('Report outside project')
    from .export_scope import snapshot,month_details
    notes=list(notes or []);original=data if data is not None else load(project/'project.json');data=snapshot(project,original,through_step,notes)
    record=dict(record or {})
    correction_allowed=((data.get('correction') or {}).get('result') or {}).get('accepted',False)
    if (any(v.get('stage')==4 for v in record.get('maps',[])) and not correction_allowed) or through_step<8 or record.get('presentation',{}).get('paper')!='A4' or not data.get('processing_result'):
        if record:notes.append('Saved validation/report not included: outside this export scope or older layout.')
        record={};folder=None
    for name in ('maps','charts'):record[name]=list(record.get(name,[]))
    if through_step<7 or not ((data.get('correction') or {}).get('result') or {}).get('accepted'):record['maps']=[v for v in record['maps'] if v['stage']!=4]

    def source_path(value):
        p=Path(value);return p.resolve() if p.is_absolute() else (project/p).resolve()

    p5_dir=phase5_results_dir(project);p5_dir.mkdir(parents=True,exist_ok=True)
    reports_dir=report_output_dir(p5_dir);reports_dir.mkdir(parents=True,exist_ok=True)
    tables_dir=p5_dir/'Tables';tables_dir.mkdir(exist_ok=True)
    figs_dir=p5_dir/'Figures';figs_dir.mkdir(exist_ok=True)
    tables={}

    if data.get('noaa'):
        noaa=data['noaa'];rows=noaa.get('months',[]);wc_dir=water_clarity_dir(project);wc_dir.mkdir(parents=True,exist_ok=True)
        tables[wc_dir/'Monthly_Kd490.csv']=(['Month','Mean Kd490 (m-1)','Rank','Coverage (%)','Selected'],[[v['month'],v.get('kd_mean'),v.get('rank'),v.get('coverage_percent'),v['month'] in data.get('months',[])] for v in rows])
        from .noaa import contributing_features
        features=[]
        for v in rows:features.extend(contributing_features(noaa,v['month']))
        tables[wc_dir/'Contributing_Cells.csv']=(['Month','Latitude','Longitude','Kd490 (m-1)','ROI overlap (m2)'],[[v['month'],c['latitude'],c['longitude'],c['kd_490'],c['overlap_area_m2']] for v in rows for c in v.get('contributing_cells',[])])
        if features:
            try:
                import geopandas as gpd
                gpd.GeoDataFrame.from_features(features,crs=4326).to_file(wc_dir/'Contributing_Cells.gpkg',driver='GPKG',index=False)
            except Exception:pass

    atl=data.get('atl') or {};local=atl.get('source_kind')=='insitu';point_label='In-situ' if local else 'ICESat-2'
    if atl.get('path') and review_rows is not None:
        selected=set(review_rows);pt_dir=insitu_dir(project) if local else icesat_dir(project);pt_dir.mkdir(parents=True,exist_ok=True)
        with source_path(atl['path']).open(encoding='utf-8-sig',newline='') as stream:
            reader=csv.DictReader(stream);headers=[k for k in (reader.fieldnames or []) if not(local and k=='confidence')];rows=[[i]+[row.get(k) for k in headers] for i,row in enumerate(reader) if i in selected]
        tables[pt_dir/('InSitu_Reviewed.csv' if local else 'ATL24_Reviewed.csv')]=(['Source row index']+headers,rows)
        tables[pt_dir/'Review_Status.csv']=(['Accepted','Minimum confidence','Start','End','Reviewed points'],[[bool(data.get('points_approved')),data.get('threshold'),(data.get('point_date_filter') or {}).get('start'),(data.get('point_date_filter') or {}).get('end'),len(rows)]])

    run_raw=(data.get('processing_result') or {}).get('run','')
    run=source_path(run_raw) if run_raw else None
    if data.get('processing_result') and run and (run/'status.json').is_file():
        status=load(run/'status.json')
        if not any(v['stage']==3 for v in record['maps']):record['maps'].append(dict(path=status['combined_raster'],stage=3,sha256=digest(status['combined_raster'])))
        if not record.get('context'):record['context']={'months_detail':month_details(run)}
    correction=((data.get('correction') or {}).get('result') or {})
    if correction.get('accepted') and not any(v['stage']==4 for v in record['maps']):
        for item in load(source_path(correction['run'])/'status.json')['artifacts']:
            if item['kind']=='corrected':record['maps'].append(dict(path=item['path'],stage=4,sha256=item['sha256']))
    if quality:
        record['source_hashes']={**record.get('source_hashes',{}),**quality.get('source_hashes',{})}
        for chart in quality.get('charts',[]):
            group=chart.get('group','')
            if (through_step>=6 and group.startswith(('Models ','Huber '))) or (through_step>=4 and group in ('ICESat-2','Point quality','ICESat-2 review','Reference points') or through_step>=7 and group=='Correction diagnostics'):
                if not any(c['path']==chart['path'] for c in record['charts']):record['charts'].append(chart)

    for chart in record.get('charts',[]):
        if cancelled():raise InterruptedError('Finalization cancelled;project sources preserved')
        src=source_path(chart['path'])
        if src.is_file():
            dst=figs_dir/src.name
            if src!=dst.resolve():shutil.copy2(src,dst)
    if folder:
        pdf_src=report_output_dir(folder)/'Bathymetrix_AI_Report.pdf'
        if not pdf_src.is_file():pdf_src=folder/'DepthOrbit_Report.pdf'
        if pdf_src.is_file() and pdf_src!=reports_dir/'Bathymetrix_AI_Report.pdf':shutil.copy2(pdf_src,reports_dir/'Bathymetrix_AI_Report.pdf')
        for src_csv in artifact_output_dir(folder,'table').glob('*.csv'):
            dst_csv=tables_dir/src_csv.name
            if src_csv!=dst_csv:shutil.copy2(src_csv,dst_csv)

    if any(v.get('stage')==4 for v in record.get('maps',[])):
        rows=(((data.get('correction') or {}).get('review') or {}).get('audit') or {}).get('rows',[])
        if rows:
            p4_dir=phase4_results_dir(project);p4_dir.mkdir(parents=True,exist_ok=True)
            fields=['id','status','reason','source_value','source_height','source_datum','datum_shift_m','control_height','target_datum','map_height','residual_m']
            tables[p4_dir/'Control_Point_Review.csv']=(fields,[[row.get(key) for key in fields] for row in rows])

    metrics=record.get('metrics',{})
    if metrics:
        tables[tables_dir/'Accuracy_Metrics.csv']=(['Map','N Truth','R2','RMSE (m)','MAE (m)','Bias (m)','wMAPE (%)'],[[name]+[m.get(k) for k in ('N','R2','RMSE','MAE','Bias','wMAPE')] for name,m in metrics.items()])

    from ...qgis_interface.studio.export_summary import duration
    timing=load(project/'process-timings.json') if (project/'process-timings.json').is_file() else {}
    operations=[v for v in timing.get('operations',[]) if int(v.get('step',0))<=through_step and not v.get('reset_ids')]
    tables[tables_dir/'Process_Timing.csv']=(['Step','Operation','Status','Duration (mm:ss)','Seconds'],[[v.get('step'),v.get('operation'),v.get('status'),duration(v.get('duration_seconds')),v.get('duration_seconds')] for v in operations])

    for dest,pair in tables.items():
        if cancelled():raise InterruptedError('Finalization cancelled')
        dest.parent.mkdir(parents=True,exist_ok=True);headers,rows=pair
        with dest.open('w',encoding='utf-8-sig',newline='') as f:
            writer=csv.writer(f);writer.writerow(headers);writer.writerows(rows)

    final_map=next((v['path'] for v in record.get('maps',[]) if v.get('stage')==4),None) or next((v['path'] for v in record.get('maps',[]) if v.get('stage')==3),None)
    if final_map and Path(final_map).is_file():
        try:
            from ...core.pipeline import generate_3d_seabed_png
            generate_3d_seabed_png(str(final_map),str(artifact_output_dir(p5_dir,'figure')/'5_Plot_3D_Seabed.png'),type('_F',(),{'pushInfo':lambda *a:None,'isCanceled':cancelled})())
        except Exception:pass

    process_log=(project/'process.log').read_text(encoding='utf-8') if (project/'process.log').is_file() else None
    if process_log is not None:(reports_dir/'Project_Process_Log.txt').write_text(process_log,encoding='utf-8')

    validation='External validation: Not performed' if not record.get('metrics') else 'Validation comparison: '+record.get('role','Calculated; see report')
    stages=['Study area','NOAA water clarity','Imagery and monthly composites',point_label+' review','Water Mask and OSW','Global SDB','Spatial correction','Reports and validation']
    notes += ['Monthly composites: '+('review accepted' if data.get('reviewed') else 'not accepted'), point_label+' selection: '+('accepted' if data.get('points_approved') else 'not accepted'), 'Water Mask: '+('accepted and enabled' if data.get('use_water') and (data.get('water') or {}).get('accepted') else 'not included'), 'OSW: '+('accepted and enabled' if data.get('use_osw') and (data.get('osw') or {}).get('accepted') else 'not included')]
    outcome=['Study boundary & Scenes: organized directly inside project folder.', 'Water clarity (NOAA): '+(str(water_clarity_dir(project).relative_to(project)) if data.get('noaa') else 'not included'), 'Monthly composites: '+str(sum(v.get('use',True) for v in data.get('composites',[]))), point_label+' source: '+(str((insitu_dir(project) if local else icesat_dir(project)).relative_to(project)) if atl.get('path') else 'not included'), 'Global SDB: '+(str(aggregated_results_dir(project).relative_to(project)) if any(v.get('stage')==3 for v in record['maps']) else 'not included'), 'Spatial correction: '+(str(phase4_results_dir(project).relative_to(project)) if any(v.get('stage')==4 for v in record['maps']) else 'not included')]
    for month in (record.get('context') or {}).get('months_detail',[]):outcome.append(str(month['month'])+' | Selected model: '+str(month.get('winner','Not recorded')))
    sections=[('Project summary',[project.name,'Results through step '+str(through_step)+' | '+stages[through_step-1],validation,'Year: '+str(data.get('year','Unknown'))+' | Sensor: '+str(data.get('sensor','Unknown'))+' | UTM EPSG:'+str(data.get('epsg','Unknown'))]),('Available results',outcome),('Recorded execution time',['Cumulative work through step: '+duration(sum(v.get('duration_seconds',0) for v in operations) if operations else None),timing.get('coverage','Earlier/unrecorded work is unknown.')]+['Step '+str(v.get('step'))+' | '+str(v.get('operation'))+' | '+str(v.get('status'))+' | '+duration(v.get('duration_seconds')) for v in operations]),('Status and notes',notes or ['See Folder_Guide.html and Outputs_Index.csv for the project layout.'])]
    if not folder:
        from ...qgis_interface.studio.export_summary import write_summary
        write_summary(reports_dir/'Bathymetrix_AI_Report.pdf','Project results',sections,cancelled)
    (reports_dir/'Export_Summary.txt').write_text('Generated by Bathymetrix-AI Studio\n\n'+'\n\n'.join(name+'\n'+'\n'.join(lines) for name,lines in sections),encoding='utf-8')
    return str(p5_dir)
