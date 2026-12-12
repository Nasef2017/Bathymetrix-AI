"""Keep native GeoPandas/PROJ decoding failures outside the QGIS process."""
import importlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace


def _worker_environment(source):
    from .worker_security import worker_environment
    return worker_environment(source)


def _worker_command(request_path):
    from ...infrastructure.dependency_manager import _resolve_qgis_python_executable
    from .worker_security import worker_command
    return worker_command(_resolve_qgis_python_executable(), __file__, request_path)


def save_points_isolated(path, area, start, end, threshold, request, output, log, cancelled=lambda: False):
    if cancelled():raise InterruptedError('ATL24 import cancelled')
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='ba-read-') as ipc, tempfile.TemporaryDirectory(prefix='d-',dir=output) as staging:
        ipc=Path(ipc);staging=Path(staging)
        payload=dict(path=str(Path(path).resolve()),area=dict(wgs84=area.wgs84,epsg=area.epsg),
                     start=start,end=end,threshold=threshold,request=request,output=str(staging))
        request_path=ipc/'request.json';request_path.write_text(json.dumps(payload),encoding='utf-8')
        (ipc/'events.jsonl').touch()
        process=None
        with (ipc/'worker.log').open('w',encoding='utf-8') as worker_log,(ipc/'events.jsonl').open(encoding='utf-8') as events:
            try:
                environment=os.environ.copy();environment['PYTHONDONTWRITEBYTECODE']='1'
                for _k,_v in (('OMP_NUM_THREADS','1'),('OPENBLAS_NUM_THREADS','1'),('MKL_NUM_THREADS','1'),('GDAL_CACHEMAX','64')):
                    environment.setdefault(_k,_v)
                if os.name=='nt' and not environment.get('PYTHONHOME') and sys.prefix:
                    environment['PYTHONHOME']=sys.prefix
                plugin_root=Path(__file__).resolve().parents[2]
                extra_paths=[str(plugin_root.parent),str(plugin_root)]
                existing_pp=[p for p in environment.get('PYTHONPATH','').split(os.pathsep) if p]
                environment['PYTHONPATH']=os.pathsep.join(dict.fromkeys(extra_paths+existing_pp))
                process=subprocess.Popen(_worker_command(request_path),stdin=subprocess.DEVNULL,  # nosec B603
                    stdout=worker_log,stderr=subprocess.STDOUT,env=_worker_environment(environment), cwd=str(Path(__file__).resolve().parents[2]),
                    creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                pending='';started=time.monotonic()
                while True:
                    if cancelled():raise InterruptedError('ATL24 import cancelled')
                    pending+=events.read();lines=pending.split('\n');pending=lines.pop()
                    for line in lines:
                        if line:log(json.loads(line)['message'])
                    if process.poll() is not None:break
                    if time.monotonic()-started>1800:raise TimeoutError('ATL24 file reader timed out. Downloaded source retained; QGIS session retained.')
                    time.sleep(.05)
                if process.returncode:
                    raise RuntimeError('ATL24 file reader stopped (exit 0x%08X). Downloaded source retained; QGIS session retained.' % (process.returncode & 0xffffffff))
                result_path=ipc/'result.json'
                if not result_path.is_file():raise RuntimeError('ATL24 file reader returned no result; source file retained.')
                response=json.loads(result_path.read_text(encoding='utf-8'))
                if 'error' in response:raise ValueError(response['error'])
                if cancelled():raise InterruptedError('ATL24 import cancelled before publication')
                result=response['result']
                expected=('atl24_points.csv','atl24_provenance.json') if result else ('empty-result.json',)
                for name in expected:
                    if not (staging/name).is_file():raise ValueError('ATL24 file reader output is incomplete')
                for name in expected:os.replace(staging/name,output/name)
                if result:result['path']=str(output/'atl24_points.csv')
                return result
            finally:
                if process is not None and process.poll() is None:
                    process.terminate()
                    try:process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill();process.wait(timeout=5)


def _worker_main(request_path):
    # No QGIS/Qt imports: the reader owns its independent native PROJ state.
    dll_handles=[]
    if os.name=='nt':
        for entry in os.environ.get('PATH','').split(os.pathsep):
            if entry and Path(entry).is_dir():
                try:dll_handles.append(os.add_dll_directory(entry))
                except OSError:pass
    plugin=Path(__file__).resolve().parents[2]
    for p in (str(plugin),str(plugin.parent)):
        if p not in sys.path:sys.path.insert(0,p)
    root=Path(request_path).parent
    with (root/'events.jsonl').open('a',encoding='utf-8') as stream:
        def log(message):
            stream.write(json.dumps(dict(message=str(message)))+'\n');stream.flush()
        try:
            payload=json.loads(Path(request_path).read_text(encoding='utf-8'))
            decoder=importlib.import_module(plugin.name+'.core.studio_adapters.atl_decode')
            result=decoder.save_points(payload['path'],SimpleNamespace(**payload['area']),payload['start'],payload['end'],payload['threshold'],payload['request'],payload['output'],log)
            response=dict(result=result)
        except Exception as error:response=dict(error=f'{type(error).__name__}: {error}')
        (root/'result.json').write_text(json.dumps(response),encoding='utf-8')


if __name__=='__main__':_worker_main(sys.argv[1])
