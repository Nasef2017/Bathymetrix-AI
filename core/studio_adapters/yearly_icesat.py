"""Sequential, resumable annual ATL24 requests; unchanged source measurements."""
import csv,hashlib,json,math,os,sqlite3,time,uuid
from collections import OrderedDict
from contextlib import contextmanager,closing
from datetime import date
from pathlib import Path
from importlib.metadata import version
from .providers import json_atomic,file_hash
from .progress import report
from .atl_times import utc_time


def windows(start,end):
    first,last=date.fromisoformat(start),date.fromisoformat(end)
    if first>last:raise ValueError('Start date must not exceed end date')
    rows=[]
    for year in range(first.year,last.year+1):
        lo=max(first,date(year,1,1));hi=min(last,date(year,12,31))
        # Whole-second UTC request bounds are documented. Adjacent closed windows
        # meet at midnight, avoiding fractional-second gaps at year transitions.
        stop=str(date(year+1,1,1))+'T00:00:00Z' if year<last.year else str(hi)+'T23:59:59Z'
        rows.append(dict(year=year,start=str(lo),end=str(hi),request_end_utc=stop))
    return rows


def stop(cancelled):
    if cancelled():raise InterruptedError('ATL24 yearly download cancelled; completed years retained')


def local(root,value):
    path=Path(value).resolve()
    if not path.is_relative_to(Path(root).resolve()):raise ValueError('ATL24 batch artifact outside its request')
    return path


@contextmanager
def locked(folder):
    import msvcrt
    handle=(folder/'request.lock').open('a+b')
    if handle.tell()==0:handle.write(b'0');handle.flush()
    handle.seek(0)
    try:msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
    except OSError:
        handle.close();raise ValueError('An identical yearly ICESat-2 download is already running')
    try:yield
    finally:handle.seek(0);msvcrt.locking(handle.fileno(),msvcrt.LK_UNLCK,1);handle.close()


class CheckpointError(ValueError):pass

def verified_result(folder,entry):
    for name,sha in entry.get('files',{}).items():
        try:actual=file_hash(local(folder,name))
        except OSError as error:raise CheckpointError('Saved annual artifact is unavailable. Retry starts a fresh request;previous files retained.') from error
        if actual!=sha:raise CheckpointError('Saved annual ICESat-2 artifact changed. Files retained; retry starts a fresh request.')
    if entry['status']=='empty':
        receipts=[local(folder,name) for name in entry.get('files',{}) if Path(name).name=='empty-result.json']
        if not receipts or not any(json.loads(p.read_text(encoding='utf-8')).get('status')=='verified_empty_after_read' for p in receipts):
            raise CheckpointError('Annual empty result has no verified receipt; retry the download.')
        return None
    return json.loads(local(folder,entry['result_path']).read_text(encoding='utf-8'))


def merge(folder,entries,area,start,end,threshold,log,cancelled):
    result_entries=[entry for entry in entries if entry['status']=='complete']
    if not result_entries:return None
    if len(entries)==1:return verified_result(folder,result_entries[0])
    headers=[];height_fields=set();references=set();total=0
    for entry in result_entries:
        result=verified_result(folder,entry);height_fields.add(result.get('height_field'));references.add(result.get('height_reference'));total+=result['count']
        with local(folder,result['path']).open(encoding='utf-8',newline='') as stream:
            for name in (csv.DictReader(stream).fieldnames or []):
                if name not in headers:headers.append(name)
    if len(height_fields)!=1 or len(references)!=1:raise ValueError('Annual height metadata differ; all yearly sources retained for review')
    if 'time_ns' not in headers:headers.append('time_ns')
    output=folder/'combined';output.mkdir(exist_ok=True);target=output/'atl24_points.csv';temporary=output/'atl24_points.csv.part'
    metadata={key:[] for key in ('longitude','latitude','confidence','heights','timestamps_utc')}
    duplicates=0;unknown=0;processed=0;received=0;sources=[]
    with closing(sqlite3.connect(output/'boundary-row-index.sqlite')) as db,temporary.open('w',encoding='utf-8',newline='') as stream:
        db.execute('DROP TABLE IF EXISTS seen');db.execute('CREATE TABLE seen (digest TEXT PRIMARY KEY, content TEXT NOT NULL, last_batch INTEGER, batch_count INTEGER, maximum INTEGER)')
        writer=csv.DictWriter(stream,fieldnames=headers);writer.writeheader()
        for ordinal,entry in enumerate(result_entries):
            stop(cancelled);result=verified_result(folder,entry)
            provenance_path=local(folder,Path(result['path']).with_name('atl24_provenance.json'))
            provenance=json.loads(provenance_path.read_text(encoding='utf-8'))
            if provenance.get('project_crs')!=f'EPSG:{area.epsg}' or provenance.get('vertical_conversion') is not False:raise ValueError('Annual coordinate/vertical policy mismatch')
            received+=provenance.get('received_count',result['count']);sources.append(dict(year=entry['year'],path=result['path'],provenance=str(provenance_path),count=result['count']))
            times=result.get('timestamps_utc',[]);count=0
            with local(folder,result['path']).open(encoding='utf-8',newline='') as source:
                for index,row in enumerate(csv.DictReader(source)):
                    if index%1000==0:stop(cancelled)
                    if index>=result['count']:raise ValueError('Annual CSV exceeds its recorded point count')
                    stamp=utc_time(times[index]) if len(times)==result['count'] else utc_time(row.get('time_ns'))
                    row['time_ns']=stamp or '';keep=True
                    if stamp:
                        # Only exact returned rows with a real source timestamp can
                        # match. Preserve duplicate multiplicity WITHIN each batch;
                        # remove only duplicated occurrences ACROSS annual batches.
                        content=json.dumps({k:v for k,v in row.items() if k},sort_keys=True,separators=(',',':'));digest=hashlib.sha256(content.encode()).hexdigest()
                        old=db.execute('SELECT content,last_batch,batch_count,maximum FROM seen WHERE digest=?',(digest,)).fetchone()
                        if old:
                            if old[0]!=content:raise ValueError('Boundary-row identity collision')
                            n=old[2]+1 if old[1]==ordinal else 1;keep=n>old[3]
                            db.execute('UPDATE seen SET last_batch=?,batch_count=?,maximum=? WHERE digest=?',(ordinal,n,max(n,old[3]),digest))
                        else:db.execute('INSERT INTO seen VALUES (?,?,?,?,?)',(digest,content,ordinal,1,1))
                    else:unknown+=1  # Never invent time or merge undated observations.
                    if keep:
                        writer.writerow(row)
                        for key in ('longitude','latitude','confidence','heights'):metadata[key].append(result[key][index])
                        metadata['timestamps_utc'].append(stamp)
                    else:duplicates+=1
                    processed+=1;count+=1
                    if processed%1000==0:report(log,90+10*processed/max(1,total),100,'Combining saved annual ATL24 points')
            if count!=result['count']:raise ValueError('Annual CSV count differs from saved result')
            db.commit()
    stop(cancelled);os.replace(temporary,target)
    count=len(metadata['longitude']);height_field=next(iter(height_fields));height_reference=next(iter(references))
    json_atomic(output/'atl24_provenance.json',dict(endpoint='atl24x',client_version=version('sliderule'),source_crs='See annual source provenance',project_crs=f'EPSG:{area.epsg}',vertical_conversion=False,spatial_request='polygon_exterior_only',interior_rings_omitted=len(area.wgs84['coordinates'])-1,local_spatial_filter=False,start=start,end=end,confidence_threshold=threshold,time_field='time_ns',time_reference='UTC',count=count,received_count=received,received_count_includes_batch_overlap=True,dated_count=sum(v is not None for v in metadata['timestamps_utc']),annual_sources=sources,cross_batch_duplicate_rows_removed=duplicates,undated_rows_not_deduplicated=unknown,merge_policy='Exact timestamped full-row cross-batch multiset union; no spatial clipping or height conversion'))
    log(f'Combined annual ATL24 points: {count:,}; repeated cross-batch rows removed: {duplicates:,}. Original yearly files retained.')
    if unknown:log(f'{unknown:,} undated rows retained without duplicate inference.')
    return dict(path=str(target),count=count,request_threshold=threshold,height_field=height_field,height_reference=height_reference,start=start,end=end,time_field='time_ns',time_reference='UTC',**metadata)


def download(area,start,end,folder,*,threshold,log,cancelled,fetch):
    if threshold is None or not math.isfinite(threshold) or not 0<=threshold<=1:raise ValueError('Choose a confidence threshold between0 and1 before downloading ATL24')
    if area.wgs84['type']!='Polygon':raise ValueError('The ICESat-2 connector requires a single Polygon; MultiPolygon is not supported yet.')
    plan=windows(start,end);identity=hashlib.sha256(json.dumps(dict(policy='annual-exterior-v1',roi=area.wgs84,epsg=area.epsg,start=start,end=end,threshold=threshold,client=version('sliderule')),sort_keys=True).encode()).hexdigest()
    group=Path(folder)/'yearly'/identity[:24];group.mkdir(parents=True,exist_ok=True);batch=None;state=None
    for path in sorted(group.glob('batch-*/batch.json'),key=lambda p:p.stat().st_mtime,reverse=True):
        try:saved=json.loads(path.read_text(encoding='utf-8'))
        except (OSError,ValueError):log('Unreadable yearly checkpoint retained; starting another request.');continue
        if saved.get('identity')==identity and saved.get('status') in ('running','paused','cancelled','failed'):
            batch=path.parent;state=saved;break
    if batch is None:
        batch=group/('batch-'+uuid.uuid4().hex[:12]);batch.mkdir();state=dict(schema=1,identity=identity,status='running',plan=plan,years=[])
    with locked(batch):
        if state.get('transport_policy')!='annual-geoparquet-short-path-v5':
            uncertain=[entry for entry in state['years'] if entry.get('status')=='empty']
            if uncertain:
                state.setdefault('legacy_unverified_empty_years',[]).extend(uncertain);state['years']=[entry for entry in state['years'] if entry.get('status')!='empty'];log('Rechecking legacy empty years:previous transport did not verify missing files. Saved nonempty years retained.')
        state['transport_policy']='annual-geoparquet-short-path-v5'
        state['status']='running';json_atomic(batch/'batch.json',state)
        try:
            for index,window in enumerate(plan):
                stop(cancelled);year=window['year'];entry=next((v for v in state['years'] if v['year']==year),None)
                report(log,90*index/len(plan),100,f'ATL24 annual batches: {index}/{len(plan)} complete · {year}')
                if entry:
                    verified_result(batch,entry);log(f'Verified saved ATL24 year {year}; no service request repeated.');continue
                started=time.perf_counter();log(f'Downloading ATL24 year {year} · {index+1}/{len(plan)} · {window["start"]} to {window["end"]}')
                result=fetch(area,window['start'],window['end'],batch/f'year-{year}',threshold=threshold,log=log,request_end_utc=window['request_end_utc'])
                if result:
                    result_path=Path(result['path']).parent/'download-result.json';json_atomic(result_path,result)
                    files=[result_path,Path(result['path']),Path(result['path']).with_name('atl24_provenance.json')]
                    provenance=json.loads(files[-1].read_text(encoding='utf-8'))
                    if provenance.get('source_parquet'):files.append(local(batch,provenance['source_parquet']))
                    entry=dict(**window,status='complete',result_path=str(result_path),files={str(p):file_hash(p) for p in files},count=result['count'])
                else:
                    year_folder=batch/f'year-{year}'
                    receipts=[p for p in year_folder.rglob('*') if p.is_file() and p.name in ('catalog.json','empty-result.json','source-atl24.parquet')] if year_folder.exists() else []
                    if not any(p.name=='empty-result.json' and json.loads(p.read_text(encoding='utf-8')).get('status')=='verified_empty_after_read' for p in receipts):
                        raise ValueError('ATL24 returned no verified output; annual request cannot be marked empty.')
                    entry=dict(**window,status='empty',count=0,files={str(p):file_hash(p) for p in receipts})
                state['years'].append(entry);json_atomic(batch/'batch.json',state)
                duration=time.perf_counter()-started;log(f'Finished ATL24 year {year}: {entry["count"]:,} points · {int(duration)//60:02d}:{int(duration)%60:02d}'+(' (empty window; skipped cleanly)' if entry['status']=='empty' else ''))
                report(log,90*(index+1)/len(plan),100,f'ATL24 annual batches: {index+1}/{len(plan)} complete')
            stop(cancelled);result=merge(batch,state['years'],area,start,end,threshold,log,cancelled)
            if result:result.update(year_batch_folder=str(batch),year_batches=[dict(year=v['year'],count=v['count'],status=v['status']) for v in state['years']])
            state.update(status='complete',count=result['count'] if result else 0,result_path=result['path'] if result else None);json_atomic(batch/'batch.json',state);report(log,100,100,'All annual ATL24 batches complete · review before Accept');return result
        except BaseException as error:
            from .engine import workflow
            from .checkpoint import Paused
            state.update(status='unusable' if isinstance(error,CheckpointError) else 'paused' if isinstance(error,Paused) else 'cancelled' if isinstance(error,InterruptedError) else 'failed',error=dict(type=type(error).__name__,message=str(error)));json_atomic(batch/'batch.json',state);raise
