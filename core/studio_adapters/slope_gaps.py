"""Bounded post-slope interpolation;never fills original missing samples."""
import os
from pathlib import Path
import numpy as np


def _stop(cancelled):
    if cancelled():raise InterruptedError('Slope-gap interpolation cancelled')


def interpolate(source,valid_source,*,max_gap,radius,cancelled=lambda:False,progress=lambda *v:None):
    import rasterio
    from rasterio.windows import Window
    from scipy.ndimage import label,binary_dilation
    if type(max_gap) is not int or not 1<=max_gap<=100:raise ValueError('Gap size must be1..100pixels')
    if type(radius) is not int or not 1<=radius<=30:raise ValueError('Search radius must be1..30pixels')
    source=Path(source);temporary=source.with_suffix('.filled.part.tif');mask_path=source.with_name('interpolated-pixels.tif');filled=0
    structure=np.ones((3,3),dtype=bool)
    with rasterio.open(source) as src,rasterio.open(valid_source) as original:
        if (src.crs,src.transform,src.width,src.height)!=(original.crs,original.transform,original.width,original.height):raise ValueError('Interpolation grid differs')
        profile=src.profile.copy();mask_profile={**profile,'dtype':'uint8','nodata':0}
        windows=list(src.block_windows(1));halo=max_gap+radius+2
        with rasterio.open(temporary,'w',**profile) as dst,rasterio.open(mask_path,'w',**mask_profile) as masks:
            dst.update_tags(**src.tags());dst.set_band_description(1,src.descriptions[0]);masks.update_tags(display_kind='interpolated_pixels',description='IDW estimates in newly slope-rejected cells only;not new observations')
            for number,(_,window) in enumerate(windows,1):
                _stop(cancelled);x=max(0,int(window.col_off)-halo);y=max(0,int(window.row_off)-halo)
                w=min(src.width,int(window.col_off+window.width)+halo)-x;h=min(src.height,int(window.row_off+window.height)+halo)-y
                expanded=Window(x,y,w,h);crop=(slice(int(window.row_off)-y,int(window.row_off+window.height)-y),slice(int(window.col_off)-x,int(window.col_off+window.width)-x))
                data=src.read(1,window=expanded,masked=True).filled(np.nan);raw=original.read(1,window=expanded,masked=True).filled(np.nan)
                valid=np.isfinite(raw);donors=np.isfinite(data);gaps=valid&~donors;labels,_=label(gaps,structure);domains,_=label(valid,structure)
                result=data.copy();mask=np.zeros(data.shape,dtype='uint8')
                # Halo >= maximum component pixel count + radius: any eligible
                # connected component influencing a core cell is fully visible.
                for ident in np.unique(labels[crop]):
                    if not ident:continue
                    _stop(cancelled);ys,xs=np.where(labels==ident)
                    if len(ys)>max_gap or min(ys)==0 or min(xs)==0 or max(ys)==h-1 or max(xs)==w-1:continue
                    component=labels==ident;ring=binary_dilation(component,structure)&~component
                    if not donors[ring].all():continue  # Reject shoreline/original NoData boundaries.
                    values=[]
                    for cy,cx in zip(ys,xs):
                        y0=max(0,cy-radius);y1=min(h,cy+radius+1);x0=max(0,cx-radius);x1=min(w,cx+radius+1)
                        dy,dx=np.where(donors[y0:y1,x0:x1]&(domains[y0:y1,x0:x1]==domains[cy,cx]));dy=dy+y0;dx=dx+x0
                        distance=(dy-cy)**2+(dx-cx)**2;keep=(distance>0)&(distance<=radius**2)
                        dy,dx,distance=dy[keep],dx[keep],distance[keep]
                        # A donor ray must stay in the original valid domain.
                        ray=[]
                        for ay,ax in zip(dy,dx):
                            n=max(abs(int(ay-cy)),abs(int(ax-cx)))+1
                            ry=np.rint(np.linspace(cy,ay,n)).astype(int);rx=np.rint(np.linspace(cx,ax,n)).astype(int)
                            ray.append(bool(valid[ry,rx].all()))
                        ray=np.asarray(ray,dtype=bool);dy,dx,distance=dy[ray],dx[ray],distance[ray]
                        if not len(distance):break
                        weight=1.0/distance;values.append(float(np.dot(data[dy,dx],weight)/weight.sum()))
                    if len(values)!=len(ys):continue
                    result[ys,xs]=values;mask[ys,xs]=1
                filled+=int(mask[crop].sum());dst.write(result[crop],1,window=window);masks.write(mask[crop],1,window=window)
                progress('gap_fill',number,len(windows))
    _stop(cancelled);os.replace(temporary,source)
    return dict(interpolated_pixels=filled,interpolation_mask=mask_path.name,method='IDW',power=2,max_gap_pixels=max_gap,search_radius_pixels=radius,connectivity=8,donors='Original retained pixels only;no iterative propagation;valid-domain rays',policy='Enclosed slope-created gaps only;original source NoData preserved')


def slope_audit(path,limit,*,cancelled=lambda:False,progress=lambda *v:None):
    import rasterio
    from rasterio.windows import Window
    from scipy.ndimage import distance_transform_edt,convolve
    total=0;exceeding=0
    with rasterio.open(path) as src:
        kx=np.array([[-1,0,1],[-2,0,2],[-1,0,1]],dtype=float)/(8*src.transform.a);ky=kx.T
        windows=list(src.block_windows(1))
        for number,(_,window) in enumerate(windows,1):
            _stop(cancelled);x=max(0,int(window.col_off)-2);y=max(0,int(window.row_off)-2)
            w=min(src.width,int(window.col_off+window.width)+2)-x;h=min(src.height,int(window.row_off+window.height)+2)-y
            data=src.read(1,window=Window(x,y,w,h),masked=True).filled(np.nan);valid=np.isfinite(data)
            crop=(slice(int(window.row_off)-y,int(window.row_off+window.height)-y),slice(int(window.col_off)-x,int(window.col_off+window.width)-x))
            if not valid.any():progress('slope_recheck',number,len(windows));continue
            if not valid.all():
                idx=distance_transform_edt(~valid,return_distances=False,return_indices=True);data[~valid]=data[tuple(idx[:,~valid])]
            slope=np.degrees(np.arctan(np.hypot(convolve(data,kx,mode='nearest'),convolve(data,ky,mode='nearest'))))
            total+=int(valid[crop].sum());exceeding+=int((valid&(slope>limit))[crop].sum())
            progress('slope_recheck',number,len(windows))
    return dict(evaluated_pixels=total,remaining_above_limit=exceeding,limit_degrees=limit,recheck_action='Report only;no second rejection pass')
