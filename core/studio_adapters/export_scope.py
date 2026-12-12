"""Read-only export scope. Never runs science or promotes a preview to accepted."""
import copy,json,hashlib
from pathlib import Path

def snapshot(project,data,step,notes):
    if not 1<=step<=8:raise ValueError('Export step must be between 1 and 8')
    source=data;data=copy.deepcopy(source);stale=data.get('reset_stale',{})
    if not data.get('area'):raise ValueError('Select a study area before exporting results')
    if step<2:data['noaa']=None
    if step<3:data.update(composites=[],files=[],reviewed=False)
    if step<4:data.update(atl=None,points_approved=False)
    if '2' in stale:data.update(composites=[],files=[]);notes.append('Imagery not included: review required after Reset')
    if step<5:data.update(water=None,osw=None,use_water=False,use_osw=False)
    if step<6:data['processing_result']=None
    elif data.get('processing_result'):
        try:
            from ...qgis_interface.studio.processing_ui import input_signature
            from .runtime_paths import is_stage3_path
            result=data['processing_result'];run=Path(result['run']).resolve()
            if '5' in stale or not is_stage3_path(project,run):raise ValueError('reset or result outside project')
            if input_signature(source,project)!=result.get('input_signature'):raise ValueError('accepted inputs changed')
            if result.get('used_osw',False)!=bool(source.get('use_osw')) or result.get('used_water',False)!=bool(source.get('use_water')):raise ValueError('processing boundary changed')
            status=json.loads((run/'status.json').read_text(encoding='utf-8'))
            if status.get('status')!='complete':raise ValueError('run is incomplete')
            for p in [status['combined_raster']]+[v[k] for v in status['outputs'] for k in ('raw_raster','filtered_raster') if v.get(k)]:
                if not is_stage3_path(project,p) or not Path(p).is_file():raise ValueError('map missing or outside project')
        except (ValueError,OSError,KeyError) as error:
            notes.append('Stage 3 not included: '+str(error));data['processing_result']=None
    correction=data.get('correction') or {};result=correction.get('result') or {}
    if step<7:data['correction']=None
    elif result.get('accepted'):
        try:
            if not data.get('processing_result') or '6' in stale:raise ValueError('baseline is stale')
            form_hash=hashlib.sha256(json.dumps(source.get('correction_inputs'),sort_keys=True).encode()).hexdigest()
            if result.get('form_signature')!=form_hash:raise ValueError('control settings changed')
            folder=Path(result['run']).resolve()
            from .runtime_paths import is_stage4_path
            if not is_stage4_path(project,folder):raise ValueError('outside project')
            status=json.loads((folder/'status.json').read_text(encoding='utf-8'))
            if status.get('status')!='complete':raise ValueError('run incomplete')
            from .engine import workflow
            from .spatial_correction import verify_snapshot
            verify_snapshot(project,status['baseline'],status['controls'])
            for item in status['artifacts']:
                p=Path(item['path']).resolve()
                if not p.is_relative_to(folder) or hashlib.sha256(p.read_bytes()).hexdigest()!=item['sha256']:raise ValueError('correction artifact changed')
        except (ValueError,OSError,KeyError) as error:
            notes.append('Stage 4 not included: '+str(error));data['correction']=None
    else:
        if step>=7 and correction.get('candidate'):notes.append('Stage 4 preview is not accepted; not exported as a final map.')
        data['correction']=None
    for key in ('water','osw'):
        if '4' in stale and data.get(key):notes.append(key+' not included: review required after Reset');data[key]=None
    if step>=5:
        from .engine import workflow
        from .domain import intersection
        for key in ('water','osw'):
            if data.get('use_'+key) and (data.get(key) or {}).get('accepted'):
                try:intersection(data,project,use_water=key=='water',use_osw=key=='osw')
                except (ValueError,OSError,KeyError) as error:
                    notes.append(key+' not included: '+str(error));data[key]=None
                    if data.get('processing_result'):
                        notes.append('Stage 3/4 not included: accepted processing boundary changed');data['processing_result']=None;data['correction']=None
    if data.get('noaa'):
        noaa=data['noaa']
        if noaa.get('roi')!=data['area'] or str(noaa.get('year'))!=str(data['year']):notes.append('NOAA not included: study area/year changed');data['noaa']=None
    return data

def month_details(run):
    rows=[]
    for output in json.loads((run/'status.json').read_text(encoding='utf-8')).get('outputs',[]):
        row={'month':output['image_id'].split(':')[0],'winner':output.get('winner','Not recorded')}
        if output.get('search_folder'):
            search=Path(output['search_folder']).resolve()
            if not (search.is_relative_to(run.parents[1]) or search.is_relative_to(run.parent)):raise ValueError('Model comparison outside derived results')
            info=json.loads((search/'search.json').read_text(encoding='utf-8'));bench=(search/info['benchmark_folder']).resolve()
            if not bench.is_relative_to(search):raise ValueError('Benchmark outside model search')
            result=json.loads((bench/'benchmark.json').read_text(encoding='utf-8'));row.update(ranking=result.get('ranking',{}).get('ranked',[]),selection=result.get('feature_selection'))
        rows.append(row)
    return rows
