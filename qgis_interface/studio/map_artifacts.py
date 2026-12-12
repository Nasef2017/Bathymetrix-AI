"""Discover typed Stage3 outputs including legacy names without rewriting them."""
import json
from pathlib import Path

def outputs(record):
    result=[dict(label='Global SDB · combined monthly Median',path=record['combined_raster'],kind='combined',purpose='Final temporal Median;seafloor elevation in metres')]
    for row in record['outputs']:
        stamp=row['image_id'].split(':')[0];filtered=Path(row['filtered_raster']);lineage=filtered.parent/'lineage.json'
        meta=json.loads(lineage.read_text(encoding='utf-8')) if lineage.is_file() else {}
        if Path(row['raw_raster']).is_file():result.append(dict(label=stamp+' · Raw prediction',path=row['raw_raster'],kind='raw',purpose='Monthly model prediction before spatial/slope filters'))
        median=filtered.parent/meta.get('spatial_median_file',f"spatial-median{meta.get('median_size',3)}x{meta.get('median_size',3)}.tif")
        if median.is_file():result.append(dict(label=stamp+' · Spatial Median only',path=str(median),kind='median',purpose='Intermediate spatial Median;before slope rejection/filling'))
        result.append(dict(label=stamp+' · Final monthly SDB',path=str(filtered),kind='filtered',purpose='Monthly result after chosen Stage6 filters'))
        detail=meta.get('interpolation') or {};mask=filtered.parent/detail.get('interpolation_mask','interpolated-pixels.tif')
        if mask.is_file():result.append(dict(label=stamp+' · IDW filled pixels (mask)',path=str(mask),kind='mask',purpose='Binary mask:1=estimated filled pixel;not a depth map'))
    return result
