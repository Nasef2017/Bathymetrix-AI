"""Human-readable source/output/cache guide, preserving Masterflow phase order."""
import csv,datetime,hashlib,html,json,os,shutil,uuid
from pathlib import Path
from .runtime_paths import (layout_version, project_path, materials_dir, project_cache,
                            aggregated_results_dir, PHASE_NAMES, LAYOUT_MARKER)

PHASES=('Phase_01_Preprocessing','Phase_02_Filtering','Phase_03_Initial_Modeling')


def ensure_layout(project):
    root=Path(project)
    version=layout_version(root)
    root.mkdir(parents=True,exist_ok=True)
    if version==2:
        marker=root/LAYOUT_MARKER
        if not marker.exists():
            with marker.open('x',encoding='utf-8') as stream:
                json.dump({'schema':'bathymetrix.project-layout','version':2},stream,indent=2)
        for phase in PHASE_NAMES:(root/phase).mkdir(exist_ok=True)
        for name in ('Figures','Tables','Reports'):(root/PHASE_NAMES[4]/name).mkdir(exist_ok=True)
    materials_dir(root).mkdir(parents=True,exist_ok=True)
    if version==2:
        for name in ('Study_Area','Imagery','ICESat-2','InSitu','Control_Points'):
            (materials_dir(root)/name).mkdir(exist_ok=True)
    project_cache(root).mkdir(exist_ok=True)
    return root


def preserve_previous_protocol(project,protocol_id):
    """Copy old scientific outputs once before a protocol change; never move inputs."""
    root=ensure_layout(project);status=aggregated_results_dir(root)/'status.json'
    if not status.is_file():return None
    data=json.loads(status.read_text(encoding='utf-8'))
    if data.get('scientific_protocol',{}).get('id')==protocol_id:return None
    archive=project_cache(root)/'Previous_Results'/('r-'+datetime.datetime.now().strftime('%y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:4])
    archive.mkdir(parents=True,exist_ok=False);files={}
    targets=[p for p in root.iterdir() if p.is_dir() and (p.name.startswith('Scene_') or p.name=='Aggregated_Results' or p.name in PHASE_NAMES[2:])]
    if layout_version(root)==2:
        for phase in PHASE_NAMES[:2]:targets.extend(p for p in (root/phase).glob('Scene_*') if p.is_dir())
    for source in targets:
        if source.is_symlink() or source.is_junction():raise ValueError('Previous output folder is a link; it was retained unchanged')
        if any(p.is_symlink() or p.is_junction() for p in source.rglob('*')):raise ValueError('Nested output link detected; previous results retained unchanged')
        destination=archive/source.relative_to(root);destination.parent.mkdir(parents=True,exist_ok=True);shutil.copytree(source,destination)
    if (root/'project.json').is_file():shutil.copyfile(root/'project.json',archive/'project.json')
    for path in archive.rglob('*'):
        if path.is_file():
            with path.open('rb') as stream:files[path.relative_to(archive).as_posix()]=hashlib.file_digest(stream,'sha256').hexdigest()
    (archive/'RESTORE.json').write_text(json.dumps(dict(original_project=str(root),previous_protocol=data.get('scientific_protocol'),
        purpose='Prior outputs and project snapshot. Relative file paths map back to the original project root.',files=files),indent=2),encoding='utf-8')
    return archive


def write_guide(project,*,external_cache=None,detailed=False):
    root=ensure_layout(project);rows=[]
    def add(order,scene,phase,path,purpose,rebuildable):
        path=Path(path);exists=path.is_dir()
        count=size=None
        if detailed and exists:
            items=[p for p in path.rglob('*') if p.is_file() and p.name not in ('Outputs_Index.csv','Cache_Index.csv','Folder_Guide.html')]
            count=len(items);size=round(sum(p.stat().st_size for p in items)/1048576,3)
        try:relative=path.relative_to(root).as_posix()
        except ValueError:relative=str(path)
        rows.append(dict(Order=order,Scene=scene,Phase=phase,Folder=relative,State='Present' if exists else 'Created when needed',
            Files='' if count is None else count,Size_MB='' if size is None else size,Purpose=purpose,Rebuildable=rebuildable))
    add(1,'','Materials',materials_dir(root),'Original imagery, reference observations and survey source snapshots. Preserve these files.','No — source data')
    for index,(relative,purpose) in enumerate([
        ('Materials/Water_Clarity','NOAA water-clarity ranking and source dates'),
        ('Materials/Imagery/Source_Scenes','Acquired ROI bands and source metadata'),
        ('Materials/Imagery/Monthly_Composites','Reviewed monthly RGB and spectral composites'),
        ('Materials/Imagery/Imported_Composites','Imported composite inputs and band mapping'),
        ('Materials/ICESat-2','ATL24 downloads, provenance and accepted selection'),
        ('Materials/InSitu','Imported survey snapshots and provenance'),
        ('derived/water','Water-mask candidates and accepted boundary'),
        ('derived/osw','OSW candidates and accepted boundary')],2):
        add(index,'','Inputs and preparation',project_path(root,relative),purpose,'No — source/review data')
    for legacy in ('noaa','img','imagery_roi','icesat2','derived/rgb','derived/spectral','derived/reference-points'):
        if (root/legacy).is_dir():add(9,'','Legacy location',root/legacy,'Existing source/review files read in place','No — existing source data')
    descriptions=('Aligned Log/Ratio feature stack, exact band recipe and study masks. Sunglint disabled.',
        'Retained/rejected point audit and Huber diagnostics',
        'Model comparison, feature selection, scoring rounds, saved model and period SDB map')
    for index,phase in enumerate(PHASES):
        if layout_version(root)==2:
            add(10+index,'',phase,root/phase,descriptions[index],'Yes — requires accepted Materials and saved settings')
            scenes=sorted((root/phase).glob('Scene_*'))
            for scene in scenes:
                if scene.is_dir():add(10+index,scene.name,phase,scene,descriptions[index],'Yes — preserve for reproducibility')
        else:
            for scene in sorted(root.glob('Scene_*')):
                if scene.is_dir():add(10+index,scene.name,phase,scene/phase,descriptions[index],'Yes — requires accepted Materials and saved settings')
    add(20,'','Aggregated results',aggregated_results_dir(root),'Median of every accepted period SDB map; no temporal subset search','Yes — requires period SDB maps')
    for phase in PHASE_NAMES[3:]:
        add(21,'',phase,project_path(root,'Aggregated_Results/'+phase),'Spatial correction or scientific validation outputs','Yes — requires accepted inputs and settings')
    cache_rows=[('Previews',project_cache(root)/'scene_rgb','Display previews','Yes'),
        ('Quality_Views',project_cache(root)/'quality-views','Review figures','Yes'),
        ('View_Receipts',project_path(root,'derived/view-cache'),'Verified view receipts','Yes'),
        ('Model_Checkpoints',project_cache(root)/'stage3-checkpoints','Completed data checkpoints used for resume','Yes — deleting loses resume progress'),
        ('Previous_Results',project_cache(root)/'Previous_Results','Backup before scientific protocol changes','No — retained result history')]
    if external_cache is not None:cache_rows.insert(0,('Shared_Previews',Path(external_cache)/'scene_rgb','Configured shared preview cache outside this project','Yes'))
    for index,(label,path,purpose,rebuildable) in enumerate(cache_rows,30):add(index,'',label,path,purpose,rebuildable)
    fields=list(rows[0]);index=root/'Outputs_Index.csv'
    for target,content in ((index,rows),(project_cache(root)/'Cache_Index.csv',[r for r in rows if r['Order']>=30])):
        temporary=target.with_suffix('.tmp')
        with temporary.open('w',encoding='utf-8-sig',newline='') as stream:
            writer=csv.DictWriter(stream,fieldnames=fields);writer.writeheader();writer.writerows(content)
        os.replace(temporary,target)
    legacy_notice=''
    saved_status=aggregated_results_dir(root)/'status.json'
    if saved_status.is_file():
        try:
            if not json.loads(saved_status.read_text(encoding='utf-8')).get('scientific_protocol',{}).get('id'):
                legacy_notice='<p><strong>Existing results were created before this scientific update. Run Processing to produce the updated results. Original observations are retained.</strong></p>'
        except (OSError,ValueError):
            legacy_notice='<p>Existing result status could not be verified. Source observations are retained.</p>'
    body=[]
    for row in rows:
        body.append('<tr>'+''.join('<td>'+html.escape(str(row.get(field,'')))+'</td>' for field in fields if field not in ('Order',))+'</tr>')
    page='<!doctype html><html lang="en"><meta charset="utf-8"><title>Bathymetrix-AI folders</title><style>body{font:15px Arial;margin:28px;color:#20344c}table{border-collapse:collapse;width:100%}th,td{border:1px solid #ccd6e0;padding:8px;text-align:left}th{background:#eaf1f7}tr:nth-child(even){background:#f7f9fb}</style><h1>Bathymetrix-AI — Materials, outputs and cache</h1><p>00_Materials → Phase 01 → Phase 02 → Phase 03 (monthly scenes and aggregated results) → Phase 04 → Phase 05. Existing unmarked projects retain their original folders. 99_Cache contains auxiliary data and resume checkpoints.</p><p>Source observations and previous result backups are preserved. Only files labelled rebuildable may be regenerated. Blank sizes mean a quick index; open this guide from Actions to refresh sizes.</p><table><thead><tr>'+''.join('<th>'+html.escape(field)+'</th>' for field in fields if field!='Order')+'</tr></thead><tbody>'+''.join(body)+'</tbody></table></html>'
    page=page.replace('<table><thead>',legacy_notice+'<table><thead>',1)
    guide=root/'Folder_Guide.html';temporary=guide.with_suffix('.tmp');temporary.write_text(page,encoding='utf-8');os.replace(temporary,guide)
    return guide
