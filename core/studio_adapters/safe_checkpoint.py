"""Data-only checkpoint codec. Never imports classes or executes stored code."""
import io
import json
import math
from pathlib import Path
import zipfile
import numpy as np

MAX_BYTES = 512 * 1024 * 1024
MAX_ITEMS = 10000


def encode(value, archive, depth=0):
    if depth > 100:
        raise ValueError('Checkpoint nesting limit exceeded')
    if value is None or type(value) in (bool, int, float, str):
        return ['scalar', value]
    if isinstance(value, np.generic):
        value = np.asarray(value)
        scalar = True
    else:
        scalar = False
    if type(value) is np.ndarray:
        if value.dtype.hasobject or value.nbytes > MAX_BYTES:
            raise ValueError('Unsupported checkpoint array')
        name = f'{len(archive.namelist())}.npy'
        stream = io.BytesIO()
        np.save(stream, value, allow_pickle=False)
        archive.writestr(name, stream.getvalue())
        return ['numpy_scalar' if scalar else 'array', name]
    if isinstance(value, Path):
        return ['path', str(value)]
    if type(value) in (list, tuple):
        return ['tuple' if type(value) is tuple else 'list',
                [encode(v, archive, depth + 1) for v in value]]
    if type(value) is dict:
        return ['dict', [[encode(k, archive, depth + 1), encode(v, archive, depth + 1)]
                         for k, v in value.items()]]
    raise ValueError('Checkpoint object requires recomputation: ' + type(value).__name__)


def decode(node, archive, depth=0, budget=None):
    if budget is None:
        budget = [0, 0]
    budget[0] += 1
    if budget[0] > 100000:
        raise ValueError('Checkpoint node limit exceeded')
    if depth > 100 or not isinstance(node, list) or len(node) != 2:
        raise ValueError('Invalid checkpoint node')
    kind, value = node
    if kind == 'scalar' and (value is None or type(value) in (bool, int, float, str)):
        return value
    if kind == 'path' and isinstance(value, str):
        return Path(value)
    if kind in ('array', 'numpy_scalar') and isinstance(value, str):
        if not value.endswith('.npy') or not value[:-4].isdigit():
            raise ValueError('Invalid array reference')
        payload = archive.read(value)
        stream = io.BytesIO(payload)
        version = np.lib.format.read_magic(stream)
        if version == (1, 0):
            shape, _, dtype = np.lib.format.read_array_header_1_0(stream)
        elif version == (2, 0):
            shape, _, dtype = np.lib.format.read_array_header_2_0(stream)
        else:
            raise ValueError('Unsupported NumPy checkpoint version')
        count = math.prod(shape) * dtype.itemsize
        budget[1] += count
        if dtype.hasobject or count > MAX_BYTES or budget[1] > MAX_BYTES or count != len(payload) - stream.tell():
            raise ValueError('Invalid checkpoint array size or dtype')
        result = np.load(io.BytesIO(payload), allow_pickle=False)
        if not isinstance(result, np.ndarray) or result.dtype.hasobject:
            raise ValueError('Unsafe array')
        return result[()] if kind == 'numpy_scalar' else result
    if kind in ('list', 'tuple') and isinstance(value, list):
        result = [decode(v, archive, depth + 1, budget) for v in value]
        return tuple(result) if kind == 'tuple' else result
    if kind == 'dict' and isinstance(value, list):
        return {decode(k, archive, depth + 1, budget): decode(v, archive, depth + 1, budget) for k, v in value}
    raise ValueError('Unsupported checkpoint node')


def read_archive(path, key, scope):
    if path.stat().st_size > MAX_BYTES:
        raise ValueError('Checkpoint too large')
    with zipfile.ZipFile(path) as archive:
        items = archive.infolist()
        if len(items) > MAX_ITEMS or len({i.filename for i in items}) != len(items):
            raise ValueError('Invalid checkpoint entries')
        if sum(i.file_size for i in items) > MAX_BYTES:
            raise ValueError('Checkpoint expansion limit exceeded')
        if archive.getinfo('checkpoint.json').file_size > 16 * 1024 * 1024:
            raise ValueError('Checkpoint metadata too large')
        meta = json.loads(archive.read('checkpoint.json'))
        if meta.get('schema') != 'bathymetrix.data-checkpoint.v1' or meta.get('key') != key or meta.get('scope') != scope:
            raise ValueError('Checkpoint identity mismatch')
        return meta, decode(meta['result'], archive)
