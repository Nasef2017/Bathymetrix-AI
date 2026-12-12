"""Resolve already downloaded study-area RGB without a network request."""
import json
from pathlib import Path
from ...core.studio_adapters.providers import file_hash
from ...core.studio_adapters.sr_fallback import delivery_item

def resolve(item,root,scl_mask=False):
    if root is None:return None
    root=Path(root).resolve();index=root/'roi-index.json'
    if not index.is_file():return None
    data=json.loads(index.read_text(encoding='utf-8'));record=data.get('scenes',{}).get(item['id'])
    if not record:return None
    delivery=delivery_item(root,item);assets=delivery['assets']
    keys=['B04','B03','B02'] if 'B04' in assets else (['SR_B4','SR_B3','SR_B2'] if 'SR_B4' in assets else ['red','green','blue'])
    stored=record.get('assets',{})
    if not all(key in stored and Path(stored[key]).is_file() for key in keys):return None
    if scl_mask:
        key=next((k for k in ('SCL','scl') if k in stored and Path(stored[k]).is_file()),None)
        if key is None:raise ValueError('Downloaded RGB exists, but its local SCL band is missing. Switch SCL Off or explicitly download the missing quality input.')
        keys.append(key)
    sources={}
    for key in keys:
        path=Path(stored[key]).resolve()
        if not path.is_relative_to(root):raise ValueError('Local RGB asset outside its dataset')
        sources[key]=dict(path=str(path),sha256=file_hash(path))
    return delivery,sources
