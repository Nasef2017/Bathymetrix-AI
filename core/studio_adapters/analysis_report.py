"""Narrative workflow report with native mathematical and figure artists."""
import json,html,hashlib,shutil,textwrap,os
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from .spatial_correction import write_json
from .report_book import ReportBook

def duration(value):
    if value is None:return 'Not recorded'
    minutes,seconds=divmod(float(value),60);return f'{int(minutes):02d}:{seconds:04.1f}'

def render_report(folder,record,figures):
    from .analysis_plots import frame,num
    record['presentation']={'paper':'A4','figure_format':'PNG','dpi':300,'revision':'stacked-a4-v1'}
    from .runtime_paths import report_output_dir, artifact_output_dir
    artifact_root=Path(folder)
    figure_folder=artifact_output_dir(folder,'figure');figure_folder.mkdir(parents=True,exist_ok=True)
    table_folder=artifact_output_dir(folder,'table');table_folder.mkdir(parents=True,exist_ok=True)
    folder=report_output_dir(folder);folder.mkdir(parents=True,exist_ok=True)
    ctx=record.get('context',{});point_label=ctx.get('point_source_label','ICESat-2');sections=[];html_parts=[];book=ReportBook(folder/'Bathymetrix_AI_Report.pdf');book.pdf.infodict()['Subject']=record['role']
    def page(title,lines,equations=None):
        book.section(title,lines,equations);html_parts.append('<section><h2>'+html.escape(title)+'</h2>'+''.join('<p>'+html.escape(str(line))+'</p>' for line in lines)+'</section>');sections.append(dict(title=title,lines=lines))
    def table(title,headers,rows,widths=None):
        if not rows:return
        book.table(title,headers,rows,widths);html_parts.append('<section><h2>'+html.escape(title)+'</h2><table><tr>'+''.join('<th>'+html.escape(str(h))+'</th>' for h in headers)+'</tr>'+''.join('<tr>'+''.join('<td>'+html.escape(str(v))+'</td>' for v in row)+'</tr>' for row in rows)+'</table></section>')
    timing=ctx.get('timing',{});total=timing.get('totals',{}).get('work_seconds');details=ctx.get('months_detail',[])
    overview=[ctx.get('project_name','Project'),f"Study year: {ctx.get('year','Not recorded')} | Sensor: {ctx.get('sensor','Not recorded')}",f"Working CRS: EPSG:{ctx.get('epsg','Not recorded')} | Selected months: "+', '.join(map(str,ctx.get('months') or [])),record['role'],'',f'Recorded cumulative work at report start: {duration(total)}.']
    if details:overview += ['Selected model: '+details[0].get('winner','Not recorded')]
    for key,m in record.get('metrics',{}).items():overview += [f"{key.replace('stage','Stage ')} | N Truth {m['N']:,} | RMSE {num(m['RMSE'])} m | Bias {num(m['Bias'])} m"]
    overview += ['','Internal '+point_label+' model testing and external survey comparison use different observations. Their accuracy statistics are reported separately.','Correction status: '+ctx.get('correction_state','not accepted')+'. Only accepted maps enter final before/after validation.']
    page('Project outcome',overview)
    page('1 | Study area and imagery',[f"Study polygon defines the acquisition and processing boundary in EPSG:{ctx.get('epsg','Not recorded')}.",'NOAA VIIRS Kd490 supports monthly clarity ranking when NOAA selection was used. Imported ready composites can bypass that selection.',f"Selected months: {', '.join(map(str,ctx.get('months') or [])) or 'Not recorded'}.",f"Water Mask: {'enabled' if ctx.get('use_water') else 'off'} | OSW: {'enabled' if ctx.get('use_osw') else 'off'}.",'Source bands and the study boundary are retained as recorded. Display RGB is separate from the spectral predictors.'])
    area=ctx.get('area')
    if area:
        from shapely.geometry import shape
        from shapely.ops import transform
        from pyproj import Transformer
        geometry=transform(Transformer.from_crs(4326,ctx['epsg'],always_xy=True).transform,shape(area));fig,ax=frame('Study boundary','Easting (km)','Northing (km)')
        for poly in (list(geometry.geoms) if hasattr(geometry,'geoms') else [geometry]):
            x,y=poly.exterior.xy;ax.fill(np.array(x)/1000,np.array(y)/1000,color='#2878d0',alpha=.14);ax.plot(np.array(x)/1000,np.array(y)/1000,color='#176c9c',lw=1.5)
        ax.set_aspect('equal');book.figure(fig,'Study boundary','Study boundary in the project UTM coordinate system. This defines the acquisition and processing area; it is not a validation coverage verdict.')
    for d in details:
        screening=d.get('point_quality_policy')!='no-huber-point-filter-v1'
        q=d.get('qc_reasons',{});selection=d.get('selection') or {};page('2 | Observations and feature selection',[d['month'],f"Reviewed {point_label} points: {d.get('accepted_count','Not recorded')}. Retained: {d.get('eligible_count','Not recorded')}.",(f"Huber 3-sigma rejection: {q.get('outside_3sigma_envelope','Not recorded')}" if screening else "B2/B3 point filter: Off; no Huber screening applied")+f" | Outside domain: {q.get('outside_domain','Not recorded')} | Invalid features: {q.get('invalid_features','Not recorded')}.",f"Development: {d.get('development_count','Not recorded')} | N {point_label} test: {d.get('test_count','Not recorded')}. Spatial groups can contain different point counts.",f"Training-only selection: {len(selection.get('indices',[]))} / {len(selection.get('names',[]))} features. Threshold: {num(selection.get('threshold'))}.",('The Huber trend and variance envelope screen image-specific observations. ' if screening else 'Only processing-domain and valid-feature eligibility checks were applied. ')+('In-situ training weights are 1 for every point.' if point_label=='In-situ' else 'Classification confidence is not an uncertainty in metres.')])
        rank=d.get('ranking',[])
        if rank:
            winner=rank[0];page('3 | Model selection',[d['month'],'Winner: '+winner['model'],f"Score {winner['baseline_score']:.2f}/100 | Won {winner['wins']}/{winner['rounds']} scoring-weight sensitivity rounds.",'Ranking combines R2,RMSE,wMAPE,absolute Bias and MAE. Scores are relative to the compared candidates,not accuracy percentages.','The 20 sensitivity rounds vary scoring weights;they are not 20 additional training trials.','Internal spatial testing is conditional on the recorded QC and selection workflow. External survey performance is reported separately.'])
            table(d['month']+' | Model ranking',['Rank','Model','R²','RMSE m','Score'],[[i+1,textwrap.fill(v['model'],28),num(v['metrics']['R2']),num(v['metrics']['RMSE']),f"{v['baseline_score']:.2f}"] for i,v in enumerate(rank)],[.07,.46,.14,.16,.17])
    filtering=ctx.get('filtering') or {};slope='off' if filtering.get('slope_enabled') is False else str(filtering.get('slope_limit','Not recorded'))+' degrees';page('4 | Global SDB and correction',[f"Stage 3 spatial median: {filtering.get('median_size','Not recorded')} × {filtering.get('median_size','Not recorded')} | Slope limit: {slope}.",'Monthly predictions are combined by median over available valid results. With one selected month,the combined map represents that month.',f"Correction status: {ctx.get('correction_state','not accepted')}.",f"Control datum shift: {num((ctx.get('correction_summary') or {}).get('mean_shift_m'))} m.",f"Constant control-point correction: {num((ctx.get('correction') or {}).get('offset_m'))} m (mean reference elevation minus original SDB at valid controls).",'Datum conversion and mean SDB correction are different operations. Stage 3 SDB and ICESat-2 elevations are referenced to EGM2008; no unprovided geoid transformation is inferred.','Stage 4 uses mean shift,spatial correction,or both as recorded. No Stage 4 median,slope or gap filling is added.'])
    for item in record.get('maps',[]):
        import rasterio
        with rasterio.open(item['path']) as src:
            scale=max(1,max(src.width,src.height)/600);arr=src.read(1,out_shape=(max(1,int(src.height/scale)),max(1,int(src.width/scale))),masked=True);bounds=src.bounds
        fig,ax=frame(item['name'],'Easting (km)','Northing (km)');image=ax.imshow(arr,extent=[bounds.left/1000,bounds.right/1000,bounds.bottom/1000,bounds.top/1000],cmap='viridis',origin='upper');fig.colorbar(image,ax=ax,label='Elevation (m)',shrink=.85)
        from matplotlib.ticker import MaxNLocator
        ax.xaxis.set_major_locator(MaxNLocator(4));ax.yaxis.set_major_locator(MaxNLocator(4));ax.ticklabel_format(useOffset=False,style='plain');ax.tick_params(labelsize=8);book.figure(fig,item['name'],'Elevation is shown in metres in the recorded vertical reference. White pixels are NoData; no missing area has been filled for this report.')
    lines=[f"Supplied survey observations: {record.get('total_count','Not supplied')} | N Truth,common valid pairs: {record.get('common_count','Not supplied')}.",record['role'],'Error is SDB elevation minus reference elevation. A negative Bias means SDB elevations are lower on average.','Undefined denominators are reported as N/A. Accepted Stage 3/Stage 4 maps are compared on common valid observations.']
    if not record.get('metrics'):lines += ['No external survey statistics are available. This is a processing report.']
    page('5 | External comparison and equations',lines,[r'$e_i=\widehat{z}_i-z_i$',r'$\mathrm{RMSE}=\sqrt{\frac{1}{N}\sum_{i=1}^{N}e_i^2},\quad\mathrm{Bias}=\frac{1}{N}\sum_{i=1}^{N}e_i$',r'$R^2=1-\frac{\sum_i e_i^2}{\sum_i(z_i-\overline{z})^2},\quad\mathrm{wMAPE}=100\frac{\sum_i|e_i|}{\sum_i|z_i|}$'])
    page('Symbols and vertical correction',['z: reference elevation | z-hat: predicted elevation | N: valid matched pairs. All elevations and errors are in metres.','N Truth identifies external survey pairs;N '+point_label+' test identifies internal test observations;N Control identifies correction pairs.','For signed elevations,the datum shift is added once after sign normalization. The correction surface is added to the Stage 3 map.'],[r'$z_{\mathrm{MSL}}=z_{\mathrm{LAT}}+\Delta_{\mathrm{datum}}$',r'$z_4(x,y)=z_3(x,y)+\Delta_{\mathrm{mean}}+\widehat{r}(x,y)$'])
    table('External comparison',['Map','N Truth','R²','RMSE m','Bias m'],[[k,m['N'],num(m['R2']),num(m['RMSE']),num(m['Bias'])] for k,m in record.get('metrics',{}).items()],[.22,.22,.16,.20,.20])
    names={'1':'Study area','2':'NOAA ranking','3':'Imagery/composites','4':point_label,'5':'Water/OSW','6':'Stage 3','7':'Correction / inspection','8':'Validation / reports'};totals=timing.get('totals',{});steps=totals.get('steps',{})
    table('6 | Recorded processing time',['Workflow step','Cumulative work'],[[names[str(i)],duration(steps.get(str(i)))] for i in range(1,9)]+[['TOTAL',duration(total)]],[.70,.30])
    page('Timing coverage and output guide',['Timing coverage: '+timing.get('coverage','No timing ledger available.'),'Cumulative work sums recorded operations,including downloads and repeated retained actions. Waiting between user actions is excluded;overlapping operations can add work time. Reset-excluded operations remain in the audit trail.','Timing is captured at report start. The current report operation is still running and its final duration is available in the application Process Log after completion.','The compact interface shows decision plots only. Full model plots,feature selection and diagnostics remain in this report and its export folder.','Public outputs contain the A4 PDF report,high-resolution PNG figures and data tables. Vector figures and metadata remain internal for clear display and source-linked inspection.'])
    # Native Matplotlib artists preserve vector text/curves in the report.
    for chart in record.get('charts',[]):
        original=chart['path'];target=figure_folder/Path(original).name
        for key in ('path','meta','svg','pdf'):
            if not chart.get(key):continue
            src=Path(chart[key]);dst=figure_folder/src.name
            if src.resolve()!=dst.resolve():shutil.copy2(src,dst)
            chart[key]=str(dst)
        fig=figures.get(original)
        if fig is not None:book.figure(fig,chart['title'],figure_caption(chart,record))
        else:
            fig=plt.figure(figsize=(8.3,6.4),facecolor='white');ax=fig.add_axes([0,0,1,1]);ax.axis('off');ax.imshow(plt.imread(target));book.figure(fig,chart['title'],figure_caption(chart,record))
        html_parts.append('<section><h2>'+html.escape(chart['title'])+'</h2><img src="'+html.escape(Path(os.path.relpath(chart.get('svg') or chart['path'],folder)).as_posix())+'" alt="'+html.escape(chart['title'])+'"><footer>Generated by Bathymetrix-AI Studio</footer></section>')
    operations=timing.get('operations',[]);ops=[]
    for o in operations:
        stamp=datetime.fromisoformat(o['started_at']).astimezone(ZoneInfo('Africa/Cairo')).strftime('%m-%d %H:%M:%S');ops.append([stamp,textwrap.fill(o['operation'].replace('_',' '),25),duration(o['duration_seconds']),'Reset excluded' if o.get('reset_ids') else o['status']])
    if ops:table('Appendix | Process Log (Cairo time)',['Started','Operation','Duration','Status'],ops,[.24,.37,.17,.22])
    book.close()
    css='body{background:white;color:#173c69;font:15px Segoe UI,sans-serif;max-width:1000px;margin:30px auto}section{padding:24px 0;border-bottom:1px solid #e2e9ef}table{border-collapse:collapse;width:100%}th,td{padding:9px;border-bottom:1px solid #e2e9ef;text-align:left}img{width:100%}footer{font-size:12px;margin:8px 0;text-align:right}h2{font-size:21px}'
    # Math SVG is rendered from mathematical artists,not programming expressions.
    eq=plt.figure(figsize=(9,2.6),facecolor='white');eq.text(.03,.73,r'$\mathrm{RMSE}=\sqrt{\frac{1}{N}\sum_{i=1}^{N}(\widehat{z}_i-z_i)^2}$',fontsize=20);eq.text(.03,.31,r'$\mathrm{Bias}=\frac{1}{N}\sum_{i=1}^{N}(\widehat{z}_i-z_i)$',fontsize=20);eq.text(.03,.04,'Generated by Bathymetrix-AI Studio',fontsize=8);eq.savefig(folder/'Bathymetrix_AI_Equations.svg');plt.close(eq)
    (folder/'Bathymetrix_AI_Report.html').write_text('<html><meta charset="utf-8"><title>Bathymetrix-AI Studio report</title><style>'+css+'</style><h1>Bathymetrix-AI Studio</h1>'+''.join(html_parts)+'<section><h2>Metric equations</h2><img src="Bathymetrix_AI_Equations.svg"></section><footer>Generated by Bathymetrix-AI Studio</footer></html>',encoding='utf-8')
    write_json(folder/'Bathymetrix_AI_Metrics.json',{'Generated by':'Bathymetrix-AI Studio','Role':record['role'],'Metrics':record.get('metrics',{}),'Context':ctx,'Sections':sections})
    with (table_folder/'Bathymetrix_AI_Process_Log.csv').open('w',encoding='utf-8-sig',newline='') as f:
        import csv
        writer=csv.writer(f);writer.writerow(['Generated by Bathymetrix-AI Studio','Started (Cairo)','Operation','Duration','Status']);writer.writerows(['Bathymetrix-AI Studio']+row for row in ops)
    entries=artifact_root.rglob('*') if artifact_root!=folder else folder.iterdir()
    write_json(folder/'Bathymetrix_AI_Export_Manifest.json',{p.relative_to(artifact_root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in entries if p.is_file() and p.name not in ('status.json','Bathymetrix_AI_Export_Manifest.json')})

def figure_caption(chart,record):
    name=Path(chart['path']).stem;point_label=(record.get('context') or {}).get('point_source_label','ICESat-2')
    if chart.get('group')=='Correction diagnostics':return 'N Control identifies points used for correction. Before/after agreement is a correction diagnostic,not independent external validation.'
    if 'Scatter' in name or chart.get('family')=='scatter':return 'Each marker is one valid matched pair. The dashed 1:1 line indicates agreement. N Truth denotes external survey pairs; N '+point_label+' test denotes internal held-out observations. Error is SDB minus reference elevation; the two populations are evaluated separately.'
    if 'Envelope' in name:return 'Blue observations are retained and orange observations are rejected by the image-specific Huber 3-sigma envelope. The envelope describes the fitted spectral relationship, not independently measured depth uncertainty.'
    if 'Variance' in name:return 'Squared residuals are compared with the recorded fitted variance curve and its floor. No additional filtering is introduced by the report.'
    if 'Trend' in name:return 'The spectral ratio is compared with training-source elevation. The fitted RANSAC trend and retained/rejected observations reproduce the saved quality-control receipt.'
    if 'Feature_Selection' in name:return 'Selection uses development data only. Coloured bars are retained, grey bars are excluded, and the dashed threshold is the actual recorded selection threshold. Selection correlation is different from model importance.'
    if 'Residual' in name:return 'Residuals show where predictions are higher or lower than the reference. Zero is agreement. Stage 3 and accepted Stage 4 use common valid survey pairs.'
    if 'Bias' in name:return 'Each point summarises mean error within a 5-m elevation band. This diagnostic trend is not an additional correction model and does not replace overall Bias.'
    return 'This figure reproduces the recorded observations and outputs. It does not introduce a new fit,filter or accuracy claim.'
