"""Read-only attributes/native pixels for displayed Bathymetrix-AI outputs."""
import csv,math
from pathlib import Path
import numpy as np
from pyproj import Transformer

def sample_raster(path,lon,lat,indexes=None):
    import rasterio
    with rasterio.open(path) as src:
        if src.crs is None:return {'Data':'CRS missing;pixel location cannot be inferred'}
        x,y=Transformer.from_crs(4326,src.crs,always_xy=True).transform(lon,lat)
        row,col=src.index(x,y)
        result={'File':str(path),'CRS':src.crs.to_string(),'Resolution':f'{abs(src.transform.a):g} × {abs(src.transform.e):g}','Row / column':f'{row} / {col}','Unit':src.units[0] or ('m' if src.tags().get('target_quantity') in ('orthometric_height_m','depth_below_reference_m','correction_m') or src.tags().get('display_kind')=='correction_m' else 'Source units')}
        if not (0<=row<src.height and 0<=col<src.width):result['Data']='Outside raster extent';return result
        indexes=list(indexes or range(1,src.count+1));values=next(src.sample([(x,y)],indexes=indexes,masked=True))
        for band,value in zip(indexes,values):
            label=src.descriptions[band-1] or f'Band {band}'
            result[label]='NoData' if np.ma.is_masked(value) or not math.isfinite(float(value)) else repr(float(value))
        for key in ('target_quantity','vertical_reference','postprocessing','display_kind'):
            if src.tags().get(key):result[key]=src.tags()[key]
        return result

def inspect(context,cancelled=lambda:False):
    lon,lat=context['coordinate']
    map_loc={'layer':'Map location','attributes':{'Longitude':repr(lon),'Latitude':repr(lat)}}
    if context.get('epsg'):
        x,y=Transformer.from_crs(4326,context['epsg'],always_xy=True).transform(lon,lat);map_loc['attributes'].update({'UTM CRS':f'EPSG:{context["epsg"]}','Easting':repr(x),'Northing':repr(y)})
    layer_order={k:i for i,k in enumerate(context.get('layer_order',[]))}
    ordered=[]
    requested={int(v['row_index']) for v in context.get('points',[]) if v.get('row_index') is not None}
    rows={};source=context.get('point_source')
    if requested and source and Path(source).is_file():
        with Path(source).open(encoding='utf-8-sig',newline='') as stream:
            for i,row in enumerate(csv.DictReader(stream)):
                if cancelled():return []
                if i in requested:rows[i]=row
                if i>=max(requested):break
    points_rank=layer_order.get('points',9999)
    for feature in context.get('points',[]):
        attrs=dict(rows.get(int(feature['row_index']),{}) if feature.get('row_index') is not None else {})
        attrs.update({k:v for k,v in feature.items() if k!='row_index'});attrs['Source row']=feature.get('row_index');attrs['Height reference']=context.get('height_reference','Unverified');attrs['Source CSV']=source or 'Unavailable'
        if context.get('point_source_kind')=='insitu':
            attrs.pop('confidence',None);attrs['Training weight']=attrs.pop('sample_weight',1.0);attrs['Snapshot row']=attrs.pop('Source row')
        ordered.append((points_rank,{'layer':'In-situ point' if context.get('point_source_kind')=='insitu' else 'ICESat-2 point','attributes':attrs}))
    for vector in context.get('vectors',[]):
        rank=vector.get('layer_order',layer_order.get(vector.get('layer_key'),9999))
        ordered.append((rank,{'layer':vector['layer'],'attributes':vector['attributes']}))
    for raster in context.get('rasters',[]):
        if cancelled():return []
        attrs=dict(raster.get('metadata',{}))
        if raster.get('path') and Path(raster['path']).is_file():
            try:attrs.update(sample_raster(raster['path'],lon,lat,raster.get('indexes')))
            except (OSError,ValueError,RuntimeError) as error:attrs['Data']='Unable to sample: '+str(error)
        else:attrs.update(raster.get('display_pixel',{}));attrs.setdefault('Native data','Not stored locally;display RGB is not native reflectance')
        for band,spec in raster.get('bands',{}).items():
            if cancelled():return []
            try:
                value=sample_raster(spec['path'],lon,lat,[spec.get('index',1)])
                attrs['Spectral '+band]='NoData' if value.get('Data') else next((v for k,v in value.items() if k not in ('File','CRS','Resolution','Row / column','Unit','target_quantity','vertical_reference','postprocessing','display_kind')),'NoData')
            except (OSError,ValueError,RuntimeError):attrs['Spectral '+band]='Unavailable'
        rank=raster.get('layer_order',layer_order.get(raster.get('layer_key'),9999))
        ordered.append((rank,{'layer':raster['label'],'attributes':attrs}))
    ordered.sort(key=lambda entry:entry[0])
    out=[entry for _,entry in ordered]
    if context.get('truncated_points'):out.append({'layer':'More points','attributes':{'Note':'Showing up to50 rendered points at this click;zoom in to inspect overlapping points.'}})
    out.append(map_loc)
    return out
