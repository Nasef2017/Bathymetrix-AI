"""Multilingual OpenStreetMap vector tiles rendered by QGIS, without WebGL."""
import json
import time
from pathlib import Path

from .qt_compat import QObject,Signal,QRunnable,QThreadPool


LANGUAGES = {'en','ar','fr','sw','ja','zh','it','el'}
TILEJSON_URL = 'https://tiles.openfreemap.org/planet'


def label_expression(code):
    code=code if code in LANGUAGES else 'en'
    # Vector-tile labeling must explicitly request the attributes from the decoder.
    fields=list(dict.fromkeys(['name:'+code,'name:en','name']))
    return 'coalesce('+','.join('nullif("%s", \'\')' % field for field in fields)+')'


class _Signals(QObject):
    ready=Signal(dict)
    failed=Signal(str)


class TileJsonJob(QRunnable):
    def __init__(self,cache):
        super().__init__();self.cache=Path(cache);self.signals=_Signals()

    def run(self):
        import requests
        try:
            path=self.cache/'ofm-tilejson.json'
            data=None
            if path.is_file() and time.time()-path.stat().st_mtime<86400:
                try:data=json.loads(path.read_text(encoding='utf-8'))
                except (OSError,ValueError):pass
            if data is None:
                from ...infrastructure.secure_http import data_session
                response=data_session().get(TILEJSON_URL,timeout=(5,15),headers={'User-Agent':'Bathymetrix-AI/9 (QGIS vector basemap)'})
                response.raise_for_status();data=response.json()
                self.cache.mkdir(parents=True,exist_ok=True)
                temporary=path.with_suffix('.tmp');temporary.write_text(json.dumps(data),encoding='utf-8');temporary.replace(path)
            self.signals.ready.emit(data)
        except Exception as exc:self.signals.failed.emit(str(exc))


def make_layer(tilejson,language='en'):
    from qgis.core import QgsVectorTileLayer,QgsDataSourceUri,QgsMapBoxGlStyleConverter
    from ...infrastructure.secure_http import validate_https
    tiles=tilejson.get('tiles') or []
    if not tiles or not tiles[0].startswith('https://tiles.openfreemap.org/'):
        raise ValueError('OpenFreeMap returned an unsupported vector tile endpoint')
    validate_https(tiles[0], {'tiles.openfreemap.org'})
    uri=QgsDataSourceUri();uri.setParam('type','xyz');uri.setParam('url',tiles[0]);uri.setParam('zmin',str(tilejson.get('minzoom',0)));uri.setParam('zmax',str(tilejson.get('maxzoom',14)))
    layer=QgsVectorTileLayer(bytes(uri.encodedUri()).decode(),'OpenStreetMap · Multilingual Vector')
    if not layer.isValid():raise ValueError('QGIS could not initialize the vector tile layer')
    source=Path(__file__).parent/'resources'/'style-seed.js'
    style=json.loads(source.read_text(encoding='utf-8').split('=',1)[1].strip().rstrip(';'))
    style['layers']=[row for row in style['layers'] if row.get('type')!='raster']
    converter=QgsMapBoxGlStyleConverter();converter.convert(style)
    renderer=converter.renderer();labeling=converter.labeling()
    if renderer is None or labeling is None:raise ValueError('Could not convert the basemap style: '+converter.errorMessage())
    layer.setRenderer(renderer);layer.setLabeling(labeling)
    if hasattr(layer,'setLabelsEnabled'):layer.setLabelsEnabled(True)
    set_label_language(layer,language)
    return layer


def set_label_language(layer,code):
    from .qt_compat import QFont
    labeling=layer.labeling()
    styles=labeling.styles()
    changed=0
    for style in styles:
        settings=style.labelSettings()
        if 'name' not in settings.fieldName.lower():continue
        settings.fieldName=label_expression(code);settings.isExpression=True
        text_format=settings.format();font=text_format.font();font.setFamily('Segoe UI');text_format.setFont(font);settings.setFormat(text_format)
        style.setLabelSettings(settings);changed+=1
    if not changed:raise ValueError('The vector style contains no translatable name labels')
    labeling.setStyles(styles);layer.triggerRepaint()
    return changed
