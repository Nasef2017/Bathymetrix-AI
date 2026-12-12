"""Readable display captions;internal source keys and scientific signs are preserved."""
LABELS={'id':'Point ID','source_index':'Source row','source_value':'Original value (m)','source_height':'Signed elevation (m)','source_datum':'Source datum','target_datum':'Target datum','datum_shift_m':'Datum shift (m)','control_height':'Reference elevation (m)','map_height':'SDB elevation (m)','residual_m':'Correction residual (m)','stage3_prediction':'Stage 3 elevation (m)','stage4_prediction':'Stage 4 elevation (m)','stage3_error':'Stage 3 error (m)','stage4_error':'Stage 4 error (m)','conversion_route':'Datum conversion','longitude':'Longitude (°)','latitude':'Latitude (°)','sample_weight':'Training weight','confidence':'Confidence','common_valid':'Common valid pair','source_x':'Source X','source_y':'Source Y','x':'UTM easting (m)','y':'UTM northing (m)','sigma_m':'Trend sigma (m)','height_m':'Elevation (m)','ratio':'Blue/Green log ratio','retained':'Retained','reason':'Reason','status':'Status'}
def caption(key):
    from .ui_localization import text
    return text(LABELS.get(key,key.replace('_',' ').capitalize()))

def flexible_table(table):
    from .qt_compat import QHeaderView
    table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive);table.horizontalHeader().setSectionsMovable(True);table.horizontalHeader().setMinimumSectionSize(45);table.verticalHeader().setSectionResizeMode(QHeaderView.Interactive);table.setWordWrap(True)

def decision_charts(charts):
    result=[]
    for chart in charts:
        title=chart['title'];name=__import__('pathlib').Path(chart['path']).stem
        label=None;month=''
        if chart.get('group')=='Validation':label='Stage 4 · Corrected SDB' if 'stage4' in name.lower() else 'Stage 3 · Global SDB'
        elif 'Residuals' in name:label='Residuals'
        elif 'Bias_by_Elevation' in name:label='Bias'
        elif chart.get('group','').startswith('Huber '):
            month=chart['group'].removeprefix('Huber ')
            for kind in ('Trend','Variance','Envelope'):
                if name.endswith('_'+kind):label='Huber '+kind
        elif chart.get('group','').startswith('B2/B3 '):label='B2/B3 relationship';month=chart['group'].removeprefix('B2/B3 ')
        elif chart.get('group')=='ICESat-2':label='Confidence'
        elif chart.get('group')=='Reference points':label='Point coverage' if 'Coverage' in name else 'Elevation distribution'
        if label:result.append((label,month,chart))
    return result
