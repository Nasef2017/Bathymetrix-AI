"""Read-only external control-point intake;explicit CRS,field and elevation convention."""
import csv,json,math,itertools,hashlib
from pathlib import Path
from pyproj import CRS,Transformer

def file_identity(path):
    path=Path(path).resolve()
    files=[path]
    if path.suffix.lower()=='.shp':
        files=[p for p in path.parent.iterdir() if p.stem.casefold()==path.stem.casefold() and p.suffix.lower() in ('.shp','.shx','.dbf','.prj','.cpg')]
        if not {'.shp','.shx','.dbf','.prj'} <= {p.suffix.lower() for p in files}:raise ValueError('Shapefile requires .shp,.shx,.dbf and.prj files')
    return {str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(files)}

def describe(path):
    path=Path(path)
    if path.suffix.lower()=='.csv':
        with path.open(encoding='utf-8-sig',newline='') as f:
            reader=csv.DictReader(f);fields=reader.fieldnames;rows=list(itertools.islice(reader,3))
        return {'fields':fields or [],'crs':None,'format':'CSV','samples':{key:[row.get(key) for row in rows] for key in fields or []}}
    import fiona
    with fiona.open(path) as src:
        fields=list(src.schema['properties']);rows=[dict(row['properties']) for row in itertools.islice(src,3)]
        return {'fields':fields,'crs':CRS.from_user_input(src.crs_wkt or src.crs).to_string() if src.crs_wkt or src.crs else None,'format':src.driver,'samples':{key:[str(row.get(key)) for row in rows] for key in fields}}

def load(spec):
    path=Path(spec['path']);before=file_identity(path)
    if spec.get('identity')!=before:raise ValueError('Control-point source changed;add and review it again')
    if not spec.get('vertical_confirmed') or not str(spec.get('vertical_reference','')).strip():raise ValueError('Confirm control-point vertical reference and metres first')
    if spec.get('convention') not in ('elevation','positive_depth','auto_underwater'):raise ValueError('Choose signed elevation or positive depth explicitly')
    rows=[]
    if path.suffix.lower()=='.csv':
        crs=CRS.from_user_input(spec['crs'])
        with path.open(encoding='utf-8-sig',newline='') as stream:
            for i,row in enumerate(csv.DictReader(stream)):
                rows.append((str(i),row.get(spec['x_field']),row.get(spec['y_field']),row.get(spec['z_field']),'Point'))
    else:
        import fiona
        with fiona.open(path) as src:
            if not(src.crs_wkt or src.crs):raise ValueError('Control-point CRS missing')
            crs=CRS.from_user_input(src.crs_wkt or src.crs)
            for feature in src:
                geom=feature.get('geometry');kind=geom['type'] if geom else 'Missing';coords=geom['coordinates'] if geom and kind=='Point' else [None,None]
                rows.append((str(feature.id),coords[0],coords[1],feature['properties'].get(spec['z_field']),kind))
    if file_identity(path)!=before:raise ValueError('Control-point file changed while reading')
    return crs,rows

def review(raster,spec,cancelled=lambda:False,progress=lambda e:None):
    import rasterio,numpy as np
    crs,rows=load(spec);result=[];counts={}
    from .tidal_datum import prepare
    tide,datum_meta=prepare(spec,cancelled,progress)
    with rasterio.open(raster) as src:
        if src.count!=1 or not src.crs or not src.crs.is_projected:raise ValueError('Use a single-band projected SDB map')
        if src.tags().get('target_quantity')!='orthometric_height_m':raise ValueError('This correction requires a signed orthometric-height SDB map')
        tx=Transformer.from_crs(crs,src.crs,always_xy=True);geo=Transformer.from_crs(src.crs,4326,always_xy=True)
        # Reuse native masked blocks; containing-pixel semantics stay unchanged.
        from functools import lru_cache
        from rasterio.windows import Window
        block_h,block_w=src.block_shapes[0]
        @lru_cache(maxsize=64)
        def block(br,bc):
            return src.read(1,window=Window(bc*block_w,br*block_h,min(block_w,src.width-bc*block_w),min(block_h,src.height-br*block_h)),masked=True)
        for ident,x,y,z,kind in rows:
            if cancelled():raise InterruptedError('Control-point review cancelled')
            row={'id':ident,'source_x':str(x) if isinstance(x,float) and not math.isfinite(x) else x,'source_y':str(y) if isinstance(y,float) and not math.isfinite(y) else y,'source_value':str(z) if isinstance(z,float) and not math.isfinite(z) else z,'status':'invalid','reason':'invalid_geometry' if kind!='Point' else 'nonfinite_coordinates_or_height'}
            try:
                if kind!='Point':raise ValueError('Point geometry required')
                x,y,z=map(float,(x,y,z))
                if not all(math.isfinite(v) for v in (x,y,z)):raise ValueError('Nonfinite point')
                if spec['convention']=='auto_underwater':z=-abs(z) if z else 0.0
                elif spec['convention']=='positive_depth':z=-z
                x,y=tx.transform(x,y);r,c=src.index(x,y);lon,lat=geo.transform(x,y)
                row.update(x=x,y=y,longitude=lon,latitude=lat,row=int(r),column=int(c),control_height=z)
                if not(0<=r<src.height and 0<=c<src.width):row['reason']='outside_raster'
                else:
                    value=block(r//block_h,c//block_w)[r%block_h,c%block_w]
                    if np.ma.is_masked(value) or not math.isfinite(float(value)):row['reason']='map_nodata'
                    else:
                        row['reason']='tidal_model_no_coverage';shift,quality=tide.shift_to_msl(spec['datum_code'],lon,lat) if tide else (0.0,{})
                        target=z+shift
                        row.update(status='valid',reason='',source_datum=datum_meta.get('source_datum',spec.get('vertical_reference')),target_datum=datum_meta.get('target_datum',spec.get('vertical_reference')),conversion_route=datum_meta.get('route',''),sign_rule=spec['convention'],source_height=z,datum_shift_m=shift,control_height=target,map_height=float(value),residual_m=target-float(value),**quality)
            except (ValueError,TypeError,OverflowError):pass
            result.append(row);key='valid' if row['status']=='valid' else row['reason'];counts[key]=counts.get(key,0)+1
    valid_rows=[row for row in result if row['status']=='valid']
    signs={'mode':spec['convention'],'scope':'valid control/raster/model pairs','positive_input_count':sum(float(row['source_value'])>0 for row in valid_rows),'negative_input_count':sum(float(row['source_value'])<0 for row in valid_rows),'zero_input_count':sum(float(row['source_value'])==0 for row in valid_rows),'rule':'negative magnitude for underwater controls;manual override available' if spec['convention']=='auto_underwater' else spec['convention']}
    shifts=[row['datum_shift_m'] for row in valid_rows]
    conversion_summary={'valid_pairs':len(shifts),'minimum_shift_m':min(shifts) if shifts else None,'maximum_shift_m':max(shifts) if shifts else None,'mean_shift_m':float(np.mean(shifts)) if shifts else None,'formula':'control_height = source_height + datum_shift_m;source_height is signed elevation after sign normalization'}
    return {'conversion_summary':conversion_summary,'sign_normalization':signs,'rows':result,'counts':counts,'total':len(result),'valid':counts.get('valid',0),'source_identity':spec['identity'],'sampling':'containing raster pixel;row/column spatial coordinates;no source modification','source_crs':crs.to_string(),'datum_conversion':datum_meta}
