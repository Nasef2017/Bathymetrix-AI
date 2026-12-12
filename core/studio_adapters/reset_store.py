"""Scoped Reset transactions;never delete imported originals or other steps."""
import json,os,uuid,hashlib
from pathlib import Path
from datetime import datetime,timezone
from .providers import json_atomic
from .runtime_paths import layout_relative, layout_version, PHASE_NAMES, project_path

# Explicit ownership. Future unconnected phases own no files yet.
OWNED={
    0:(),
    1:('noaa','Materials/Water_Clarity'),
    2:('imagery_roi','imagery','img','Materials/Imagery','Materials/Imagery/Monthly_Composites','Materials/Imagery/Imported_Composites','derived/rgb','derived/spectral','derived/imported-composites','cache/scene_rgb','median-selection.json','local-imagery.json'),
    3:('icesat2','Materials/ICESat-2','Materials/InSitu','derived/reference-points','derived/reference-points-requests'),
    4:('derived/water','derived/osw'),
    5:('derived/stage3','derived/stage3-requests','derived/stage3-checkpoints','derived/stage3-refilter-checkpoints','cache/stage3-checkpoints','Aggregated_Results/Aggregated_Depth_Median.tif','Aggregated_Results/Aggregated_OSW_Boundary_Polygon.gpkg','Aggregated_Results/Aggregated_Intersection_Mask.tif','Aggregated_Results/prepared-inputs','Aggregated_Results/status.json','Aggregated_Results/operations.jsonl','Aggregated_Results/run_provenance.json'),
    6:('derived/stage4','derived/stage4-requests','derived/stage4-checkpoints','cache/stage4-checkpoints','Aggregated_Results/Phase_04_Adaptive_Refinement'),
    7:('derived/validation','derived/validation-requests','cache/export-diagnostics','cache/quality-views','Aggregated_Results/Phase_05_Scientific_Validation'),
}
PAUSE_STEPS={'rank_water':1,'search':2,'download':2,'build_previews':2,'complete_spectral':2,'start_composite_import':2,'preview_scene':2,'preview_median':2,'icesat':3,'generate_water':4,'resume_osw':4,'start_processing':5,'resume_adjust_map':5,'resume_correction':6}
DEPENDENTS={0:(1,2,3,4,5,6,7),1:(2,4,5,6,7),2:(4,5,6,7),3:(5,6,7),4:(5,6,7),5:(6,7),6:(7,),7:()}

def checked(root,path):
    root=Path(root).absolute();path=Path(path).absolute()
    if '..' in path.parts or '..' in root.parts:raise ValueError('Reset refuses path traversal')
    if root.is_symlink() or root.is_junction():raise ValueError('Project root cannot be a link for Reset')
    if not path.is_relative_to(root) or path==root:raise ValueError('Reset path is outside managed project outputs')
    current=path
    while current!=root:
        if current.is_symlink() or current.is_junction():raise ValueError('Reset refuses symbolic links/junctions: '+str(current))
        current=current.parent
    if not path.resolve().is_relative_to(root.resolve()):raise ValueError('Reset target escapes the project')
    return path

def inventory(root,path):
    path=checked(root,path);rows=[]
    if path.is_file():entries=[path]
    elif path.is_dir():
        entries=[]
        for base,dirs,files in os.walk(path,followlinks=False):
            for name in dirs:checked(root,Path(base)/name)
            for name in files:entries.append(checked(root,Path(base)/name))
    else:return rows
    for file in sorted(entries):
        stat=file.stat();rows.append(dict(path=file.relative_to(root).as_posix(),size=stat.st_size,mtime=stat.st_mtime_ns,inode=stat.st_ino))
    return rows

def plan(project,step):
    root=Path(project).absolute()
    if step not in OWNED or not (root/'project.json').is_file():raise ValueError('Saved Bathymetrix-AI project required for Reset')
    paths=[];files=[]
    names=[layout_relative(root, name).as_posix() for name in OWNED[step]]
    if step==5 and root.is_dir():
        for entry in sorted(root.iterdir()):
            if entry.is_dir() and entry.name.startswith('Scene_') and not (entry.is_symlink() or entry.is_junction()):
                names.append(entry.name)
    if step==5 and layout_version(root)==2:
        for phase in PHASE_NAMES[:3]:
            for entry in sorted((root/phase).glob('Scene_*')):
                if entry.is_dir():names.append(entry.relative_to(root).as_posix())
    pause=root/'paused-operation.json'
    if pause.is_file() and PAUSE_STEPS.get(json.loads(pause.read_text(encoding='utf-8')).get('action'))==step:names.append('paused-operation.json')
    # Cached displays are auxiliary,shared across steps;delete only hashes of this step's layer keys.
    data=json.loads((root/'project.json').read_text(encoding='utf-8'))
    for layer in data.get('layers',[]):
        key=layer.get('id','')
        own=step==2 and key.startswith(('median:','scene:','preview:','review:')) or step==5 and key.startswith('sdb:') or step==6 and key.startswith('correction:')
        if own:names.append(layout_relative(root,'cache/layers/'+hashlib.sha256(key.encode()).hexdigest()[:24]+'.png').as_posix())
    # A legacy Materials/Imagery parent already owns its composite children.
    # Stage each file once; layout 2 routes the children to independent roots.
    names=list(dict.fromkeys(names))
    names=[name for name in names if not any(name!=parent and Path(name).is_relative_to(Path(parent)) for parent in names)]
    for name in names:
        path=checked(root,root/name)
        if path.exists():paths.append(name);files.extend(inventory(root,path))
    return dict(project=str(root),step=step,roots=paths,cache_keys=[v['id'] for v in data.get('layers',[]) if layout_relative(root,'cache/layers/'+hashlib.sha256(v['id'].encode()).hexdigest()[:24]+'.png').as_posix() in paths],files=files,count=len(files),bytes=sum(v['size'] for v in files))

def verify(plan):
    current=globals()['plan'](plan['project'],plan['step'])
    if current!=plan:raise ValueError('Step files changed after Reset preview. Review a new confirmation.')

def stage(plan):
    verify(plan);root=Path(plan['project']);ident=uuid.uuid4().hex;folder=checked(root,root/'.reset-transactions'/ident);folder.mkdir(parents=True)
    journal={**plan,'id':ident,'state':'staging','created_at':datetime.now(timezone.utc).isoformat()};json_atomic(folder/'manifest.json',journal)
    try:
        for name in plan['roots']:
            source=checked(root,root/name);destination=checked(root,folder/'staged'/name);destination.parent.mkdir(parents=True,exist_ok=True);source.rename(destination)
        journal['state']='staged';json_atomic(folder/'manifest.json',journal);return folder,journal
    except BaseException:
        rollback(folder,journal);raise

def rollback(folder,journal):
    root=Path(journal['project']);folder=checked(root,folder)
    for name in reversed(journal['roots']):
        source=checked(root,folder/'staged'/name);destination=checked(root,root/name)
        if source.exists():
            if destination.exists():raise ValueError('Reset rollback would overwrite a file;manual recovery required: '+str(folder))
            destination.parent.mkdir(parents=True,exist_ok=True);source.rename(destination)
    from .timing import read_ledger,totals
    ledger=read_ledger(root)
    for row in ledger['operations']:
        if journal['id'] in row.get('reset_ids',[]):row['reset_ids'].remove(journal['id'])
    ledger['totals']=totals(ledger)
    if (root/'process-timings.json').exists():json_atomic(root/'process-timings.json',ledger)
    journal['state']='rolled_back';json_atomic(folder/'manifest.json',journal)

def finish(folder,journal):
    root=Path(journal['project']);folder=checked(root,folder)
    journal['state']='committed';json_atomic(folder/'manifest.json',journal)
    # Preflight ALL staged files again;never recursively delete unknown extras.
    actual=[]
    for name in journal['roots']:
        for row in inventory(root,folder/'staged'/name):
            row['path']=Path(row['path']).relative_to(folder.relative_to(root)/'staged').as_posix();actual.append(row)
    expected={v['path']:v for v in journal['files']}
    for row in journal['files']:
        relative=Path(row['path'])
        if relative.is_absolute() or '..' in relative.parts or not any(relative==Path(name) or relative.is_relative_to(Path(name)) for name in journal['roots']):raise ValueError('Invalid staged Reset file ownership')
    if any(row!=expected.get(row['path']) for row in actual):raise ValueError('Staged Reset files changed;retained for recovery at '+str(folder))
    for row in journal['files']:
        file=checked(root,folder/'staged'/row['path'])
        if file.exists():file.unlink()
    for name in journal['roots']:
        path=checked(root,folder/'staged'/name)
        if path.is_dir():
            dirs=[Path(base) for base,children,files in os.walk(path,followlinks=False)]
            for directory in reversed(dirs):checked(root,directory).rmdir()
    journal['state']='complete';json_atomic(folder/'manifest.json',journal)

def recover(project):
    root=Path(project).absolute();base=root/'.reset-transactions'
    if not base.exists():return []
    checked(root,base);data=json.loads((root/'project.json').read_text(encoding='utf-8'));committed={v['id'] for v in data.get('reset_history',[])};messages=[]
    for file in base.glob('*/manifest.json'):
        checked(root,file);journal=json.loads(file.read_text(encoding='utf-8'))
        if journal.get('state') in ('complete','rolled_back'):continue
        step=journal['step']
        allowed={layout_relative(root,name).as_posix() for name in OWNED.get(step,())}
        if step==5:
            for name in journal['roots']:
                parts=Path(name).parts
                if len(parts)==1 and parts[0].startswith('Scene_') or len(parts)==2 and parts[0] in PHASE_NAMES[:3] and parts[1].startswith('Scene_'):
                    allowed.add(name)
        if step in PAUSE_STEPS.values():allowed.add('paused-operation.json')
        for key in journal.get('cache_keys',[]):
            if step==2 and key.startswith(('median:','scene:','preview:','review:')) or step==5 and key.startswith('sdb:') or step==6 and key.startswith('correction:'):allowed.add(layout_relative(root,'cache/layers/'+hashlib.sha256(key.encode()).hexdigest()[:24]+'.png').as_posix())
        if Path(journal['project']).resolve()!=root.resolve() or any(name not in allowed for name in journal['roots']) or journal['id']!=file.parent.name:raise ValueError('Invalid Reset recovery manifest')
        if journal['id'] in committed or journal['state']=='committed':finish(file.parent,journal);messages.append('Finished interrupted Reset cleanup.')
        else:rollback(file.parent,journal);messages.append('Restored files from an interrupted uncommitted Reset.')
    return messages
