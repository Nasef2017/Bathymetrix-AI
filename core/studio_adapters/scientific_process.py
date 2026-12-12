"""Isolated Studio analysis/modeling with the live parent execution controller."""
import importlib,json,os,subprocess,sys,tempfile,time
from pathlib import Path


def _worker_environment(source):
    from .worker_security import worker_environment
    return worker_environment(source)


def _worker_command(request_path):
    from ...infrastructure.dependency_manager import _resolve_qgis_python_executable
    from .worker_security import worker_command
    return worker_command(_resolve_qgis_python_executable(), __file__, request_path)


def _retry_io(fn, *args, attempts=40, delay=0.015, **kwargs):
    """Retry transient Windows PermissionError/JSON race conditions on IPC files."""
    last = None
    for idx in range(attempts):
        try:
            return fn(*args, **kwargs)
        except (PermissionError, json.JSONDecodeError) as error:
            last = error
            if idx + 1 >= attempts:
                raise
            time.sleep(min(0.1, delay * (1 + idx // 6)))
    raise last


def _write(path, value):
    part = path.with_suffix('.part')
    text = json.dumps(value)
    _retry_io(part.write_text, text, encoding='utf-8')
    _retry_io(os.replace, part, path)


def _read_json(path):
    return _retry_io(lambda: json.loads(path.read_text(encoding='utf-8')))


def _safe_unlink(path):
    for idx in range(15):
        try:
            path.unlink()
            return
        except FileNotFoundError:
            return
        except PermissionError:
            if idx < 14:
                time.sleep(0.01)


def _studio_temp_base():
    try:
        from .runtime_paths import cache_root
        tmp_base = Path(cache_root()) / 'tmp'
        tmp_base.mkdir(parents=True, exist_ok=True)
        return str(tmp_base)
    except Exception:
        return None


def run_processing_isolated(project,root,log,cancel,options):
    options=dict(options or {});controller=options.pop('controller',None);event=options.pop('event',lambda value:None)
    allowed={'checkpoint','set_stage','is_cancel_requested','timing_summary'}
    with tempfile.TemporaryDirectory(prefix='ba-sci-', dir=_studio_temp_base(), ignore_cleanup_errors=True) as temporary:
        folder=Path(temporary);request=folder/'request.json'
        _write(request,dict(project=str(project),root=str(root),options=options,controller=controller is not None))
        events_path=folder/'events.jsonl';events_path.touch();process=None
        with (folder/'worker.log').open('w',encoding='utf-8') as worker_log,events_path.open(encoding='utf-8') as events:
            try:
                environment=os.environ.copy();environment['PYTHONDONTWRITEBYTECODE']='1';environment['MPLBACKEND']='Agg'
                environment['TEMP']=str(folder);environment['TMP']=str(folder)
                for _k,_v in (('OMP_NUM_THREADS','1'),('OPENBLAS_NUM_THREADS','1'),('MKL_NUM_THREADS','1'),('NUMEXPR_NUM_THREADS','1'),('MKL_DYNAMIC','FALSE'),('GDAL_CACHEMAX','128')):
                    environment.setdefault(_k,_v)
                if os.name=='nt' and not environment.get('PYTHONHOME') and sys.prefix:
                    environment['PYTHONHOME']=sys.prefix
                plugin_root=Path(__file__).resolve().parents[2]
                extra_paths=[str(plugin_root.parent),str(plugin_root)]
                for entry in sys.path:
                    if entry and os.path.isdir(entry) and entry not in extra_paths:
                        if any(k in entry.lower() for k in ('qgis','plugins','grass')):
                            extra_paths.append(entry)
                existing_pp=[p for p in environment.get('PYTHONPATH','').split(os.pathsep) if p]
                environment['PYTHONPATH']=os.pathsep.join(dict.fromkeys(extra_paths+existing_pp))
                process=subprocess.Popen(_worker_command(request),stdin=subprocess.DEVNULL,stdout=worker_log,stderr=subprocess.STDOUT,env=_worker_environment(environment), cwd=str(Path(__file__).resolve().parents[2]),creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))  # nosec B603
                pending=''
                while True:
                    if cancel():return dict(cancelled=True,paused=False)
                    pending+=events.read();lines=pending.split('\n');pending=lines.pop()
                    for line in lines:
                        if not line:continue
                        message=json.loads(line)
                        if 'rpc' in message:
                            method=message['rpc'];response={}
                            try:
                                if method=='cancelled':value=bool(cancel())
                                elif method in allowed and controller is not None:value=getattr(controller,method)(*message.get('args',[]),**message.get('kwargs',{}))
                                else:raise ValueError('Unsupported execution-controller request')
                                response['value']=value
                            except Exception as error:response=dict(error=str(error),type=type(error).__name__)
                            _write(folder/('rpc-'+str(int(message['id']))+'.json'),response)
                        elif 'event' in message:event(message['event'])
                        elif 'log' in message:log(message['log'])
                    if process.poll() is not None:break
                    time.sleep(.02)
                if process.returncode:raise RuntimeError('Studio calculation stopped (exit 0x%08X). QGIS session and source data retained.' % (process.returncode & 0xffffffff))
                result_path=folder/'result.json'
                if not result_path.is_file():raise RuntimeError('Studio calculation returned no result; source data retained.')
                response=_read_json(result_path)
                if 'error' in response:raise ValueError(response['error'])
                return response['result']
            finally:
                if process is not None and process.poll() is None:
                    process.terminate()
                    try:process.wait(timeout=5)
                    except subprocess.TimeoutExpired:process.kill();process.wait(timeout=5)


def _worker_main(request_path):
    dll_handles=[]
    if os.name=='nt':
        for entry in os.environ.get('PATH','').split(os.pathsep):
            if entry and Path(entry).is_dir():
                try:dll_handles.append(os.add_dll_directory(entry))
                except OSError:pass
    # Select an existing PROJ database before any scientific/QGIS imports.
    candidates=[os.environ.get('PROJ_DATA',''),os.environ.get('PROJ_LIB',''),str(Path(sys.prefix).parents[1]/'share/proj')]
    for value in candidates:
        if value and (Path(value)/'proj.db').is_file():
            os.environ['PROJ_DATA']=value;os.environ['PROJ_LIB']=value;break
    plugin=Path(__file__).resolve().parents[2]
    for p in (str(plugin),str(plugin.parent)):
        if p not in sys.path:sys.path.insert(0,p)
    qgis_prefix=os.environ.get('QGIS_PREFIX_PATH','')
    if qgis_prefix:
        qgis_py=Path(qgis_prefix)/'python'
        if qgis_py.is_dir() and str(qgis_py) not in sys.path:
            sys.path.insert(0,str(qgis_py))
        qgis_plug=qgis_py/'plugins'
        if qgis_plug.is_dir() and str(qgis_plug) not in sys.path:
            sys.path.insert(0,str(qgis_plug))
    folder=Path(request_path).parent;payload=json.loads(Path(request_path).read_text(encoding='utf-8'))
    with (folder/'events.jsonl').open('a',encoding='utf-8') as events:
        def send(value):events.write(json.dumps(value)+'\n');events.flush()
        class RemoteController:
            sequence=0
            last_checks=None
            def call(self,method,*args,**kwargs):
                # Point validation can check thousands of times per second.
                # Coalesce only repeated read/check calls for at most 50 ms;
                # stage changes and timing requests always reach the parent.
                if self.last_checks is None:self.last_checks={}
                key=(method,str(args))
                previous=self.last_checks.get(key)
                cacheable=(method=='cancelled' or method=='checkpoint' and not kwargs)
                if cacheable and previous and time.monotonic()-previous[0]<.05:
                    return previous[1]
                self.sequence+=1;target=folder/('rpc-'+str(self.sequence)+'.json')
                send(dict(rpc=method,id=self.sequence,args=args,kwargs=kwargs))
                while not target.is_file():time.sleep(.01)
                response=_read_json(target);_safe_unlink(target)
                if 'error' in response:
                    if response.get('type')=='ExecutionPaused':
                        from importlib import import_module
                        raise import_module(plugin.name+'.core.execution_control').ExecutionPaused(response['error'])
                    if response.get('type')=='InterruptedError':raise InterruptedError(response['error'])
                    raise RuntimeError(response['error'])
                value=response.get('value')
                if cacheable:self.last_checks[key]=(time.monotonic(),value)
                return value
            def checkpoint(self,*args,**kwargs):return self.call('checkpoint',*args,**kwargs)
            def set_stage(self,*args,**kwargs):return self.call('set_stage',*args,**kwargs)
            def is_cancel_requested(self):return self.call('is_cancel_requested')
            def timing_summary(self):return self.call('timing_summary')
        remote=RemoteController()
        try:
            import pyproj
            pyproj.datadir.set_data_dir(os.environ.get('PROJ_DATA') or pyproj.datadir.get_data_dir())
            runner=importlib.import_module(plugin.name+'.qgis_interface.studio.processing_task')
            options=payload['options'];options['event']=lambda value:send(dict(event=value))
            if payload['controller']:options['controller']=remote
            result=runner.run_processing(payload['project'],payload['root'],lambda text:send(dict(log=str(text))),lambda:remote.call('cancelled'),options)
            response=dict(result=result)
        except Exception as error:response=dict(error=f'{type(error).__name__}: {error}')
        _write(folder/'result.json',response)


if __name__=='__main__':_worker_main(sys.argv[1])
