"""Current B2/B3 point relationships before ML; study-only review, not acceptance."""
import csv,math
from pathlib import Path
import numpy as np

def build(project,folder,data,rows,record,cancelled,progress):
    from .analysis import checkpoint,sha
    from .analysis_plots import frame,publish,quality_plots
    from .point_diagnostics import verified_rows
    from .sensors import sensor_schema
    from .point_filter_policy import policy
    from .point_quality import POLICY,huber_variance_fit
    from .project_input import _local
    from pyproj import Transformer,CRS
    from shapely.geometry import shape,Point,mapping
    from shapely.ops import transform
    from shapely.prepared import prep
    from rasterio.transform import Affine
    from rasterio.vrt import WarpedVRT
    from rasterio.enums import Resampling
    from rasterio.windows import Window,transform as window_transform
    from rasterio.features import geometry_mask
    import rasterio
    checkpoint(cancelled)
    if not data.get('area') or not data.get('epsg'):raise ValueError('Choose a study area before computing B2/B3 point relationships')
    enabled=policy(data)==POLICY
    record.update(reference_review=True,point_quality_policy=policy(data),review_scope='study_area_before_final_processing_masks',months=[])
    record['review_summary']='Pre-training B2/B3 review · Filter '+('On' if enabled else 'Off')+' · Study area only. Training recalculates using the final processing boundaries and valid spectral features.'
    record.setdefault('notes',[]).append('Review does not accept or modify points,fit ML models or change the final training domain.')
    if not rows:record['notes'].append('No points in the current date/confidence selection.');return
    checked=verified_rows(project,rows,cancelled)
    atl=data.get('atl') or {};source=_local(project,atl['path'])
    if atl.get('source_kind')=='insitu':
        from .in_situ import inspect
        source,provenance,_=inspect(data,Path(project).resolve())
    else:
        from .analysis import read
        provenance=source.with_name('atl24_provenance.json')
        if atl.get('height_field') not in ('ortho_h','h_ortho') or read(provenance).get('endpoint')!='atl24x':raise ValueError('Verified ATL24 orthometric height source required')
    record['source_hashes'][str(source)]=sha(source);record['source_hashes'][str(provenance)]=sha(provenance)
    if not data.get('reviewed'):
        record['notes'].append('Accept monthly composites before computing B2/B3 relationships.');return
    composites=[r for r in data.get('composites',[]) if r.get('use',True)]
    if not composites:record['notes'].append('No accepted monthly composites available.');return
    if len({r['month'] for r in composites})!=len(composites):raise ValueError('Review requires distinct monthly composites')
    schema=sensor_schema(data['sensor']);crs=CRS.from_epsg(data['epsg'])
    if not crs.utm_zone:raise ValueError('Point review requires the project UTM CRS')
    tx=Transformer.from_crs(4326,crs,always_xy=True);study_wgs=shape(data['area'])
    if study_wgs.is_empty or not study_wgs.is_valid:raise ValueError('Invalid study polygon;no automatic repair')
    study=transform(tx.transform,study_wgs);prepared=prep(study)
    x,y=tx.transform([r['longitude'] for r in checked],[r['latitude'] for r in checked]);x=np.asarray(x);y=np.asarray(y)
    heights=np.array([r.get('height') if r.get('height') is not None else np.nan for r in checked],dtype=float)
    inside=np.array([prepared.covers(Point(a,b)) if np.isfinite([a,b]).all() else False for a,b in zip(x,y)])
    resolution=schema.resolution;west,south,east,north=study.bounds
    west=math.floor(west/resolution)*resolution;north=math.ceil(north/resolution)*resolution
    width=math.ceil((east-west)/resolution);height=math.ceil((north-south)/resolution);affine=Affine(resolution,0,west,0,-resolution,north)
    col,row=(~affine)*(x,y);cc=np.floor(col).astype(int);rr=np.floor(row).astype(int)
    inside &= (cc>=0)&(cc<width)&(rr>=0)&(rr<height)
    positions=np.flatnonzero(inside);blocks={}
    for i in positions:blocks.setdefault((int(rr[i])//512,int(cc[i])//512),[]).append(i)
    def sample(spec):
        path=_local(project,spec['path']);digest=sha(path)
        if digest!=spec['sha256']:raise ValueError('A reviewed B2/B3 band changed')
        record['source_hashes'][str(path)]=digest;values=np.full(len(checked),np.nan)
        with rasterio.open(path) as src:
            index=spec.get('index',1)
            if type(index) is not int or not 1<=index<=src.count or src.scales[index-1]!=1 or src.offsets[index-1]!=0:raise ValueError('Invalid physical SR band/index;no scale conversion guessed')
            with WarpedVRT(src,crs=crs,transform=affine,width=width,height=height,resampling=Resampling.nearest,dtype='float32',nodata=np.nan) as vrt:
                for (br,bc),idx in blocks.items():
                    checkpoint(cancelled);top,left=br*512,bc*512;window=Window(left,top,min(512,width-left),min(512,height-top));tile=vrt.read(index,window=window,masked=True).astype('float64').filled(np.nan)
                    mask=geometry_mask([mapping(study)],out_shape=tile.shape,transform=window_transform(window,affine),invert=True,all_touched=False);tile[~mask]=np.nan;values[idx]=tile[rr[idx]-top,cc[idx]-left]
        return values
    for number,composite in enumerate(sorted(composites,key=lambda r:r['month'])):
        checkpoint(cancelled);month=str(data['year'])+'-'+str(composite['month']).zfill(2)
        detail=dict(month=month,filter_enabled=enabled,selected_count=len(checked),scope=record['review_scope']);record['months'].append(detail)
        bands=(composite.get('spectral') or {}).get('bands',{});blue_key=schema.roles['blue'];green_key=schema.roles['green']
        if blue_key not in bands or green_key not in bands:
            detail['status']='unavailable';detail['reason']='Accepted Blue/Green spectral bands are required;RGB preview is insufficient.';record['notes'].append(month+': '+detail['reason']);continue
        progress(dict(percent=10+70*number/len(composites),label=month+' · Sampling '+blue_key+'/'+green_key+' at current reference points'))
        blue=sample(bands[blue_key]);green=sample(bands[green_key]);eligible=inside&np.isfinite(heights)&np.isfinite(blue)&np.isfinite(green)&(blue>0)&(green>0);idx=np.flatnonzero(eligible)
        quality=None
        if enabled:
            try:quality=huber_variance_fit(blue[idx],green[idx],heights[idx],cancelled=cancelled,progress=lambda done,total:progress(dict(percent=10+70*(number+done/total)/len(composites),label=month+' · Huber Variance Fit '+str(done)+'/'+str(total))))
            except ValueError as error:detail.update(status='fit_unavailable',reason=str(error));record['notes'].append(month+': '+str(error))
        if not enabled:detail['status']='filter_disabled'
        elif quality is not None:detail['status']='filtered'
        ratio=np.full(len(checked),np.nan)
        if quality is not None:ratio[idx]=quality.ratio
        elif len(idx):
            scale=10.0/max(min(np.percentile(blue[idx],5),np.percentile(green[idx],5)),0.0001)
            ratio[idx]=np.log(np.maximum(blue[idx]*scale,1.1))/np.log(np.maximum(green[idx]*scale,1.1))
        offsets={int(v):j for j,v in enumerate(idx)};out=[]
        for i,point in enumerate(checked):
            if not i%1024:checkpoint(cancelled)
            j=offsets.get(i);valid=j is not None;retained=(valid and bool(quality.keep[j])) if quality is not None else (valid if not enabled else None)
            reason='outside_study_area' if not inside[i] else 'invalid_height_or_blue_green' if not valid else str(quality.reasons[j]) if quality is not None else 'filter_disabled' if not enabled else 'fit_unavailable'
            out.append(dict(point,source_index=int(point['id']),month=month,height_m=heights[i],blue_sr=blue[i],green_sr=green[i],ratio=ratio[i],retained=retained,reason=reason,residual_m=quality.residual[j] if quality is not None and valid else np.nan,sigma_m=quality.sigma[j] if quality is not None and valid else np.nan,trend_inlier=bool(quality.trend_inlier[j]) if quality is not None and valid else False))
        target=folder/('Bathymetrix_AI_'+month+'_Point_Review.csv');fields=list(dict.fromkeys(k for row in out for k in row))
        with target.open('w',encoding='utf-8',newline='') as stream:
            writer=csv.DictWriter(stream,fieldnames=fields);writer.writeheader()
            for row in out:writer.writerow({k:'' if isinstance(v,(float,np.floating)) and not np.isfinite(v) else v for k,v in row.items()})
        detail.update(sampled_count=len(idx),retained_count=None if enabled and quality is None else sum(r['retained'] is True for r in out),rejected_count=int(np.sum(~quality.keep)) if quality is not None else 0,table=str(target),table_sha256=sha(target))
        if quality is not None:record['charts']+=quality_plots(folder,out,month,cancelled)
        else:
            visible=[{k:None if isinstance(v,(float,np.floating)) and not np.isfinite(v) else v for k,v in r.items()} for r in out if np.isfinite([r['ratio'],r['height_m']]).all()]
            if visible:
                fig,ax=frame(month+' · B2/B3 relationship · '+('Filter Off' if not enabled else 'Huber fit unavailable'),'Blue/Green log ratio','Elevation (m)');xx=np.array([r['ratio'] for r in visible]);yy=np.array([r['height_m'] for r in visible]);ax.scatter(xx,yy,s=10,color='#167eaf',alpha=.65,zorder=3,label='N = '+str(len(visible))+' · No Huber rejection');ax.legend(fontsize=7)
                record['charts'].append(publish(folder,'Bathymetrix_AI_'+month+'_B2_B3_Relationship',fig,ax,rows=visible,x=xx,y=yy,group='B2/B3 '+month))
        progress(dict(percent=10+70*(number+1)/len(composites),label=month+' · Reference quality review complete · sampled '+str(len(idx))+', retained '+str(detail['retained_count'])))
    for path,digest in record['source_hashes'].items():
        if sha(path)!=digest:raise ValueError('Reference quality input changed during review')
