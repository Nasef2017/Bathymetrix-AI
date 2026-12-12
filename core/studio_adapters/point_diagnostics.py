"""Actual source-point coverage and elevation distributions; no sampling or fits."""
import csv,math
from pathlib import Path
import numpy as np
from pyproj import Transformer

def points(project,folder,rows,cancelled=lambda:False):
    from .analysis import read,checkpoint
    from .analysis_plots import frame,publish,confidence_plot
    from .project_input import _same_source_number
    data=read(Path(project)/'project.json');atl=data.get('atl') or {};local=atl.get('source_kind')=='insitu';label='In-situ' if local else 'ICESat-2'
    if not rows:return []
    checked=verified_rows(project,rows,cancelled)
    tx=Transformer.from_crs(4326,data['epsg'],always_xy=True);x,y=tx.transform([p['longitude'] for p in checked],[p['latitude'] for p in checked]);height=np.array([p.get('height') if p.get('height') is not None else np.nan for p in checked],dtype=float);valid=np.isfinite(height);charts=[]
    fig,ax=frame(label+' | Point coverage','UTM easting (m)','UTM northing (m)');dots=ax.scatter(x,y,c=np.ma.masked_invalid(height),cmap='turbo_r',s=5,alpha=.8,zorder=3) if valid.any() else ax.scatter(x,y,color='#8795a4',s=5,alpha=.8,zorder=3);ax.set_aspect('equal',adjustable='box')
    if data.get('area'):
        from shapely.geometry import shape
        from shapely.ops import transform
        area=transform(tx.transform,shape(data['area']))
        for polygon in list(area.geoms) if hasattr(area,'geoms') else [area]:
            ex,ey=polygon.exterior.xy;ax.plot(ex,ey,'--',color='#526b7b',lw=1,label='Study area')
    if valid.any():fig.colorbar(dots,ax=ax,label='Elevation (m)')
    from matplotlib.ticker import MaxNLocator
    ax.xaxis.set_major_locator(MaxNLocator(4));ax.yaxis.set_major_locator(MaxNLocator(4));ax.ticklabel_format(style='plain',axis='both',useOffset=False);ax.tick_params(labelsize=9)
    ax.text(.02,.98,'N = '+str(len(checked))+(' | Training weight = 1 each' if local else ''),transform=ax.transAxes,va='top',fontsize=8);charts.append(publish(folder,'Bathymetrix_AI_'+('InSitu' if local else 'ICESat')+'_Point_Coverage',fig,ax,rows=checked,x=x,y=y,group='Reference points'))
    if valid.any():
        fig,ax=frame(label+' | Elevation distribution','Source elevation (m)','Point count');ax.hist(height[valid],bins=min(40,max(5,int(np.sqrt(valid.sum())))),color='#1680af',alpha=.85,zorder=3);ax.text(.02,.98,'N = '+str(int(valid.sum()))+' | '+str(atl.get('height_reference','Reference not verified')),transform=ax.transAxes,va='top',fontsize=7,wrap=True);charts.append(publish(folder,'Bathymetrix_AI_'+('InSitu' if local else 'ICESat')+'_Elevation_Distribution',fig,ax,group='Reference points'))
    if not local:charts.append(confidence_plot(folder,checked))
    return charts


def verified_rows(project,rows,cancelled=lambda:False):
    """Verify displayed source rows without accepting/filtering the dataset."""
    from .analysis import read,checkpoint
    from .project_input import _same_source_number
    data=read(Path(project)/'project.json');atl=data.get('atl') or {};local=atl.get('source_kind')=='insitu'
    with Path(atl['path']).open(encoding='utf-8-sig',newline='') as stream:source=list(csv.DictReader(stream))
    checked=[];seen=set();height_field=atl.get('height_field','ortho_h')
    for row in rows:
        checkpoint(cancelled);index=int(row['id'])
        if not 0<=index<len(source):raise ValueError('Point diagnostics row outside source')
        if index in seen:raise ValueError('Duplicate source row in diagnostics')
        seen.add(index);actual=source[index]
        for field in ('longitude','latitude'):
            if not math.isclose(float(row[field]),float(actual[field]),rel_tol=0,abs_tol=1e-10):raise ValueError('Point diagnostic coordinates changed')
        if row.get('height') is not None and not _same_source_number(actual[height_field],row['height']):raise ValueError('Point diagnostic elevation changed')
        if not _same_source_number(actual['confidence'],row['confidence']):raise ValueError('Point diagnostic weight/confidence changed')
        if local and float(actual['confidence'])!=1:raise ValueError('In-situ weight must be1')
        checked.append({**{k:v for k,v in row.items() if k!='confidence'},'sample_weight':1.0} if local else row)
    return checked
