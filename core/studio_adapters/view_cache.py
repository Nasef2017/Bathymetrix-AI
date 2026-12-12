"""Content-verified plot/report reuse;never bypass scientific input checks."""
from .runtime_paths import project_path
import hashlib,json
from pathlib import Path

def digest(path,cancelled=lambda:False):
    value=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda:stream.read(4*1024*1024),b''):
            if cancelled():raise InterruptedError('View verification cancelled')
            value.update(block)
    return value.hexdigest()

def identity(data,payload,kind):
    keys=('area','epsg','year','sensor','composites','reviewed','atl','point_date_filter','threshold','filter_on','point_data_filter','processing_result','correction','reset_stale')
    selected={key:data.get(key) for key in keys}
    if selected.get('atl'):selected['atl']={k:v for k,v in selected['atl'].items() if not k.startswith('_')}
    root=Path(__file__).parent;code={str(path.relative_to(root)):digest(path) for path in sorted(root.rglob('*.py')) if '__pycache__' not in path.parts}
    return hashlib.sha256(json.dumps((kind,selected,payload,code),sort_keys=True,separators=(',',':')).encode()).hexdigest()

def load(project,kind,key,cancelled=lambda:False):
    project=Path(project).resolve();entry=project_path(project, 'derived/view-cache')/kind/(key+'.json')
    if not entry.is_file():return None
    try:
        info=json.loads(entry.read_text(encoding='utf-8'));folder=Path(info['folder']).resolve()
        from .runtime_paths import is_analysis_path
        if not is_analysis_path(project, folder):return None
        for value,expected in info['sources'].items():
            if digest(value,cancelled)!=expected:return None
        for name,expected in info['files'].items():
            path=(folder/name).resolve()
            if not path.is_relative_to(folder) or digest(path,cancelled)!=expected:return None
        return folder
    except InterruptedError:raise
    except (OSError,ValueError,KeyError):return None

def store(project,kind,key,folder,record,cancelled=lambda:False):
    from .spatial_correction import write_json
    folder=Path(folder).resolve();project=Path(project).resolve()
    from .runtime_paths import is_analysis_path
    if record.get('status')!='complete' or not is_analysis_path(project, folder):return
    for path,expected in record.get('source_hashes',{}).items():
        if digest(path,cancelled)!=expected:raise ValueError('Plot source changed during publication')
    files={str(p.relative_to(folder)):digest(p,cancelled) for p in folder.rglob('*') if p.is_file() and p.resolve().is_relative_to(folder)}
    target=project_path(project, 'derived/view-cache')/kind/(key+'.json');target.parent.mkdir(parents=True,exist_ok=True)
    write_json(target,dict(folder=str(folder),files=files,sources=record.get('source_hashes',{})))
