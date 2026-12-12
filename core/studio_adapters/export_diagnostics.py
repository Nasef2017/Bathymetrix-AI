"""Complete available export graphics from existing receipts; never fits SDB models."""
from .runtime_paths import project_path
import csv,uuid,shutil
from pathlib import Path
from .spatial_correction import write_json,sha

def build(project,payload,*,cancelled=lambda:False,progress=lambda e:None):
    from .analysis import read
    from . import view_cache
    project=Path(project);key=view_cache.identity(read(project/'project.json'),payload,'export')
    cached=view_cache.load(project,'export',key,cancelled)
    if cached is not None:progress(dict(percent=100,label='Reusing verified export plots and report'));return cached
    folder=_build(project,payload,cancelled=cancelled,progress=progress);record=read(folder/'status.json')
    view_cache.store(project,'export',key,folder,record,cancelled);return folder

def _build(project,payload,*,cancelled=lambda:False,progress=lambda e:None):
    from .analysis import read,quality,metrics,checkpoint
    from .point_diagnostics import points
    from .analysis_plots import scatter,validation_plots,report_bundle,start_report_figures
    project=Path(project);data=read(project/'project.json');step=payload['step'];folder=project_path(project, 'cache/export-diagnostics')/('plots-'+uuid.uuid4().hex);folder.mkdir(parents=True);record=dict(status='complete',kind='export_diagnostics',charts=[],source_hashes={},notes=[])
    saved_complete=None;analysis_info=payload.get('analysis_info')
    if step==8 and analysis_info and not analysis_info.get('stale'):
        prior=Path(analysis_info['run']).resolve()
        from .runtime_paths import is_validation_path
        if not is_validation_path(project,prior):raise ValueError('Report source outside project')
        candidate=read(prior/'status.json')
        if candidate.get('status')=='complete' and candidate.get('kind') in ('validation','processing_report'):
            for path,expected in candidate.get('source_hashes',{}).items():
                if sha(path)!=expected:raise ValueError('Saved comparison source changed')
            manifest_path=prior/'Bathymetrix_AI_Export_Manifest.json';files_ok=False
            if manifest_path.is_file():
                manifest=read(manifest_path);files_ok=True
                for name,expected in manifest.items():
                    asset=(prior/name).resolve()
                    if not asset.is_relative_to(prior) or not asset.is_file() or sha(asset)!=expected:files_ok=False;break
            if files_ok and candidate.get('charts') and all(Path(c['path']).is_file() and sha(c['path'])==c.get('sha256') for c in candidate['charts']):saved_complete=candidate

    progress(dict(percent=5,label='Preparing source-point plots'))
    if step>=4 and (data.get('atl') or {}).get('path'):
        record['charts']+=points(project,folder,payload.get('points',[]),cancelled);record['source_hashes'][data['atl']['path']]=sha(data['atl']['path'])
        if not payload.get('points'):record['notes'].append('Point graphics unavailable:no points in the current review selection.')
        elif not any(c['path'].endswith('Elevation_Distribution.png') for c in record['charts']):record['notes'].append('Elevation distribution unavailable:no finite verified point heights in the selection.')
    if payload.get('include_processing') and saved_complete is None:
        progress(dict(percent=25,label='Rendering saved monthly QC and model results'))
        try:
            source=quality(project,cancelled=cancelled,progress=lambda e:progress(dict(percent=25+.4*(e.get('percent') or 0),label=e.get('label','QC plots'))));q=read(source/'status.json');record['charts']+=q['charts'];record['source_hashes'].update(q['source_hashes'])
        except ValueError as error:
            if 'No computed quality diagnostics' not in str(error):raise
            record['notes'].append('Monthly Huber/model plots unavailable: no saved preparation/benchmark receipt.')
    if payload.get('include_correction'):
        import rasterio,numpy as np
        from .spatial_correction import verify_snapshot
        result=data['correction']['result'];status=read(Path(result['run'])/'status.json');verify_snapshot(project,status['baseline'],status['controls']);audit=(data['correction'].get('review') or {}).get('audit') or {};rows=[r for r in audit.get('rows',[]) if r.get('status')=='valid'];corrected=next(a for a in status['artifacts'] if a['kind']=='corrected')
        progress(dict(percent=70,label='Preparing control-point before/after plots'))
        for name,path in [('Before',status['baseline']['raster']),('After',corrected['path'])]:
            checkpoint(cancelled);actual=[];predicted=[];matched=[]
            with rasterio.open(path) as raster:
                for row in rows:
                    value=next(raster.sample([(row['x'],row['y'])],masked=True))[0]
                    if np.ma.is_masked(value) or not np.isfinite(value):continue
                    actual.append(row['control_height']);predicted.append(float(value));matched.append(row)
            if actual:record['charts'].append(scatter(folder,'Bathymetrix_AI_Control_'+name+'_Scatter','Control points | '+name+' correction',actual,predicted,metrics(actual,predicted),matched,'Correction diagnostics',population='Control'))
            record['source_hashes'][path]=sha(path)
    info=payload.get('analysis_info')
    if step==8 and info and not info.get('stale'):
        source=Path(info['run']).resolve()
        from .runtime_paths import is_validation_path
        if not is_validation_path(project,source):raise ValueError('Report source outside project')
        saved=read(source/'status.json')
        for path,digest in saved.get('source_hashes',{}).items():
            if sha(path)!=digest:raise ValueError('Saved comparison source changed')
        if saved.get('status')=='complete' and saved.get('kind') in ('validation','processing_report'):
            progress(dict(percent=85,label='Regenerating saved report and comparison plots'));start_report_figures();full={**saved,'charts':[]};full['charts']=list(saved_complete['charts']) if saved_complete is not None else validation_plots(folder,full,cancelled) if full['kind']=='validation' else [];full['charts']+=record['charts'];full['source_hashes'].update(record['source_hashes']);full['source_hashes'][str(source/'status.json')]=sha(source/'status.json')
            if full.get('rows'):
                fields=sorted({k for row in full['rows'] for k in row})
                with (folder/'Bathymetrix_AI_Validation_Matches.csv').open('w',encoding='utf-8',newline='') as stream:writer=csv.DictWriter(stream,fieldnames=fields);writer.writeheader();writer.writerows(full['rows'])
            report_bundle(folder,full);record=full
    checkpoint(cancelled);write_json(folder/'status.json',record);progress(dict(percent=100,label='Export plots ready'));return folder
