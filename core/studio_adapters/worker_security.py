"""Launch only installed plugin workers with the active QGIS Python runtime.

The installation and the active QGIS process are trusted; project directories and
arbitrary inherited Python/DLL search paths are not. No shell is involved.
"""
import json
import os
from pathlib import Path
import re
import sys

WORKERS = frozenset(('atl_process.py', 'mask_process.py', 'preview_process.py', 'scientific_process.py'))


def runtime_roots():
    roots = {Path(sys.prefix).resolve(), Path(sys.base_prefix).resolve()}
    executable = Path(sys.executable).resolve()
    # OSGeo4W/QGIS GUI executable is under <installation>/bin.
    if executable.name.lower().startswith('qgis') and executable.parent.name.lower() == 'bin':
        roots.add(executable.parent.parent)
    for prefix in tuple(roots):
        if prefix.parent.name.lower() == 'apps':
            roots.add(prefix.parent.parent)
    return roots


def _within(path, roots):
    return any(path == root or path.is_relative_to(root) for root in roots)


def worker_command(interpreter, script, request):
    executable = Path(interpreter)
    if not executable.is_absolute():
        raise ValueError('Worker interpreter must be absolute')
    executable = executable.resolve(strict=True)
    if not re.fullmatch(r'python(?:3(?:\.12)?)?(?:\.exe)?', executable.name.lower()):
        raise ValueError('Worker requires a Python interpreter, not a shell or launcher')
    if not _within(executable, runtime_roots()) or not executable.is_file():
        raise ValueError('Worker interpreter is outside the active QGIS installation')
    script = Path(script).resolve(strict=True)
    if script.parent != Path(__file__).resolve().parent or script.name not in WORKERS or not script.is_file():
        raise ValueError('Worker script is not an installed Bathymetrix-AI worker')
    request = Path(request)
    if not request.is_absolute():
        raise ValueError('Worker request must be an absolute path')
    request = request.resolve(strict=True)
    if request.suffix != '.json' or not request.is_file() or request.stat().st_size > 16 * 1024 * 1024:
        raise ValueError('Invalid worker request file')
    data = json.loads(request.read_text(encoding='utf-8'))
    if not isinstance(data, dict):
        raise ValueError('Worker request must be a JSON object')
    if script.name == 'mask_process.py':
        actions = {'osw_generate', 'osw_accept', 'complete_spectral', 'water_generate',
                   'identify_inspect', 'control_describe', 'control_review'}
        if data.get('action') not in actions or not isinstance(data.get('payload'), dict):
            raise ValueError('Unsupported mask worker action or payload')
        for field in ('response_path', 'cancel_path'):
            target = Path(data.get(field, ''))
            if not target.is_absolute() or target.resolve().parent != request.parent:
                raise ValueError('Worker IPC paths must remain in the request directory')
    elif script.name == 'preview_process.py':
        if data.get('kind') not in {'scene', 'median', 'depth'} or not isinstance(data.get('area'), dict):
            raise ValueError('Unsupported preview request')
    elif script.name == 'scientific_process.py':
        if not isinstance(data.get('options'), dict) or not all(isinstance(data.get(k), str) and '\x00' not in data[k] for k in ('project', 'root')):
            raise ValueError('Invalid scientific worker request')
    elif script.name == 'atl_process.py':
        if not isinstance(data.get('area'), dict) or not all(isinstance(data.get(k), str) and '\x00' not in data[k] for k in ('path', 'output')):
            raise ValueError('Invalid ATL worker request')
    # -s disables user-site startup; -P excludes CWD/script-directory injection.
    return [str(executable), '-s', '-P', str(script), str(request)]


def worker_environment(source):
    roots = runtime_roots()
    plugin = Path(__file__).resolve().parents[2]
    system = Path(os.environ.get('SystemRoot', 'C:/Windows')).resolve()
    env = {}
    allowed = {'SYSTEMROOT', 'WINDIR', 'SYSTEMDRIVE', 'COMSPEC', 'HOME', 'USERPROFILE',
               'APPDATA', 'LOCALAPPDATA', 'TEMP', 'TMP', 'LANG', 'LC_ALL', 'LC_CTYPE',
               'NUMBER_OF_PROCESSORS', 'PROCESSOR_ARCHITECTURE',
               'BATHYMETRIX_STUDIO_ROOT', 'BATHYMETRIX_STUDIO_CACHE',
               'MPLBACKEND', 'OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS',
               'NUMEXPR_NUM_THREADS', 'MKL_DYNAMIC', 'GDAL_CACHEMAX', 'GDAL_NUM_THREADS',
               'QT_QPA_PLATFORM'}
    for key, value in source.items():
        if key.upper() in allowed and isinstance(value, str) and '\x00' not in value:
            env[key] = value
    def paths(value, permitted):
        result = []
        for entry in value.split(os.pathsep):
            if not entry or not Path(entry).is_absolute():
                continue
            path = Path(entry).resolve()
            if path.is_dir() and _within(path, permitted):
                result.append(str(path))
        return list(dict.fromkeys(result))
    env['PATH'] = os.pathsep.join(paths(source.get('PATH', ''), roots | {system}))
    python_paths = [str(plugin.parent), str(plugin)]
    python_paths += paths(os.pathsep.join(str(p) for p in sys.path if p), roots)
    python_paths += paths(source.get('PYTHONPATH', ''), roots)
    env['PYTHONPATH'] = os.pathsep.join(dict.fromkeys(python_paths))
    env['PYTHONHOME'] = str(Path(sys.prefix).resolve())
    env['PYTHONNOUSERSITE'] = '1'
    env['PYTHONSAFEPATH'] = '1'
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    env['PYTHONIOENCODING'] = 'utf-8'
    for key in ('QGIS_PREFIX_PATH', 'OSGEO4W_ROOT', 'GDAL_DATA', 'PROJ_DATA', 'PROJ_LIB', 'GRASS_PREFIX'):
        value = source.get(key, '')
        if value and Path(value).is_absolute():
            path = Path(value).resolve()
            if path.is_dir() and _within(path, roots):
                env[key] = str(path)
    for key in ('QT_PLUGIN_PATH', 'QT_QPA_PLATFORM_PLUGIN_PATH'):
        value = paths(source.get(key, ''), roots)
        if value:
            env[key] = os.pathsep.join(value)
    return env
