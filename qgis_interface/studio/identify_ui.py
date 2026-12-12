"""Map Info tool;asynchronous local reads,never downloads source imagery."""
import json,math,threading
from pathlib import Path
from .qt_compat import QObject,Signal,QRunnable,QThreadPool,Qt
from .qt_compat import QDialog,QVBoxLayout,QTreeWidget,QTreeWidgetItem,QPushButton,QLabel,QWidget,QHBoxLayout,QLineEdit,QPlainTextEdit,QApplication,QHeaderView

_MERCATOR_R=6378137.0

def _lonlat_to_3857(lon,lat):
    clamped=max(-85.05112877980659,min(85.05112877980659,float(lat)))
    x=_MERCATOR_R*math.radians(float(lon))
    y=_MERCATOR_R*math.log(math.tan(math.pi/4.0+math.radians(clamped)/2.0))
    return x,y

class InfoSignals(QObject):
    ready=Signal(object);failed=Signal(str);finished=Signal()
class InfoJob(QRunnable):
    def __init__(self,context):super().__init__();self.context=context;self.cancel=threading.Event();self.signals=InfoSignals()
    def run(self):
        from ...core.studio_adapters.mask_process import run_isolated
        try:
            if self.cancel.is_set():return
            result=run_isolated('identify_inspect',{'context':self.context},cancelled=self.cancel.is_set)
            if not self.cancel.is_set():self.signals.ready.emit(result)
        except InterruptedError:
            pass
        except Exception as error:self.signals.failed.emit(str(error))
        finally:self.signals.finished.emit()

class IdentifyMixin:
    def build_info_controls(self,bar):
        self.info_button=QPushButton('Info');self.info_button.setCheckable(True);self.info_button.setStyleSheet('QPushButton:checked {background:#176fc0;color:white}');self.info_button.setToolTip('Identify displayed outputs. Click a point or pixel;Escape returns to pan.')
        self.info_button.toggled.connect(self.map.set_identify);self.map.toolChanged.connect(self.info_tool_changed);self.map.identifyRequested.connect(self.identify_at)
        bar.addWidget(self.info_button);self._identify_job=None;self._identify_generation=0;self._pending_identify=None;self._info_dialog=None
    def info_tool_changed(self,mode):
        self.map._identify=mode=='identify'
        self.info_button.blockSignals(True);self.info_button.setChecked(mode=='identify');self.info_button.blockSignals(False)
    def _start_identify_job(self,generation,project,context):
        job=InfoJob(context);self._identify_job=job
        def ready(rows):
            if generation!=self._identify_generation or self.project!=project or self._closing:return
            self.show_identify(rows)
        def done():
            if self._identify_job is job:self._identify_job=None
            pending=getattr(self,'_pending_identify',None)
            if pending is not None and not self._closing and not getattr(self,'_reset_in_progress',False):
                self._pending_identify=None
                p_gen,p_proj,p_ctx=pending
                if p_gen==self._identify_generation and p_proj==self.project:
                    self._start_identify_job(p_gen,p_proj,p_ctx)
        job.signals.ready.connect(ready);job.signals.failed.connect(lambda error:self.info(error) if generation==self._identify_generation else None);job.signals.finished.connect(done);QThreadPool.globalInstance().start(job)
    def identify_at(self,payload):
        if getattr(self,'_reset_in_progress',False):return
        self._identify_generation+=1;generation=self._identify_generation;project=self.project
        try:context=self.identify_context(payload)
        except (ValueError,KeyError,TypeError) as error:self.info(str(error));return
        if self._identify_job is not None:
            self._identify_job.cancel.set()
            self._pending_identify=(generation,project,context)
            return
        self._start_identify_job(generation,project,context)
    def identify_context(self,payload):
        from shapely.geometry import shape,Point
        coordinate=payload['coordinate'];lon,lat=map(float,coordinate)
        if not (-180<=lon<=180 and -90<=lat<=90):raise ValueError('Invalid map Info location')
        self.map._call('setIdentifyLocation',[lon,lat])
        layer_top=[k for k in reversed(self.map.layer_order) if k in self.map.layers]
        order_map={k:idx for idx,k in enumerate(layer_top)}
        context=dict(coordinate=[lon,lat],epsg=self.area.epsg if self.area else None,layer_order=layer_top,points=[],vectors=[],rasters=[],point_source=(self.atl or {}).get('path'),height_reference=(self.atl or {}).get('height_reference'),point_source_kind='insitu' if self.is_insitu() else 'icesat2')
        features=payload.get('points',[]);visible=self.map.layers.get('points',{}).get('visible')
        if visible:context['points']=features[:50];context['truncated_points']=len(features)>50
        for key,geometry,label,extra in [('study',self.map.geometry,'Study area',{}),('water',getattr(self.map,'water_geometry',None),'Water Mask',{'Accepted':bool((self.water_state or {}).get('accepted'))}),('osw',self.map.osw_geometry,'OSW',{'Method':(self.osw_state or {}).get('method'),'Accepted':bool((self.osw_state or {}).get('accepted'))}),('deep',self.map.deep_reference_geometry,'Deep / Dark reference',{})]:
            if geometry and self.map.layers.get(key,{}).get('visible') and shape(geometry).covers(Point(lon,lat)):context['vectors'].append(dict(layer=label,layer_key=key,layer_order=order_map.get(key,9999),attributes={'Geometry':shape(geometry).geom_type,**extra}))
        if self.map.layers.get('noaa',{}).get('visible'):
            for feature in getattr(self.map,'noaa_features',[]):
                if shape(feature['geometry']).covers(Point(lon,lat)):context['vectors'].append(dict(layer='NOAA Kd490 cell',layer_key='noaa',layer_order=order_map.get('noaa',9999),attributes=feature['properties']))
        if self.map.layers.get('validation',{}).get('visible'):
            for hit in payload.get('validation',[])[:50]:context['vectors'].append({'layer':'Validation point','layer_key':'validation','layer_order':order_map.get('validation',9999),'attributes':hit})
        if self.map.layers.get('controls',{}).get('visible'):
            for hit in payload.get('controls',[])[:50]:context['vectors'].append({'layer':'Control point','layer_key':'controls','layer_order':order_map.get('controls',9999),'attributes':{**hit,'Unit':'m','Role':'Correction control;not independent validation','Source':(self.correction_source_spec or {}).get('path','Unknown')}})
        raster_hits=set(payload.get('rasters',[]))
        ordered_rasters=[k for k in layer_top if k in raster_hits]+[k for k in payload.get('rasters',[]) if k not in order_map]
        for key in ordered_rasters:
            row=self.map.layers.get(key,{})
            if not row.get('visible') or key not in self.map.raster_layers:continue
            image,bounds,note=self.map.raster_layers[key]
            x,y=_lonlat_to_3857(lon,lat)
            if not (bounds[0]<=x<=bounds[2] and bounds[1]<=y<=bounds[3]):continue
            path=row.get('source_path') or (key[len('median:'):] if key.startswith('median:') else None) or (key[4:] if key.startswith('sdb:') else key[len('adjust-preview:'):] if key.startswith('adjust-preview:') else None)
            record=next((v for v in self.composites if v.get('path')==path),{})
            px=min(image.width()-1,max(0,int((x-bounds[0])/(bounds[2]-bounds[0])*image.width())));py=min(image.height()-1,max(0,int((bounds[3]-y)/(bounds[3]-bounds[1])*image.height())));color=image.pixelColor(px,py)
            metadata={'Layer source':path or note,'Month':record.get('month',row.get('month','Unknown')),'Year':record.get('year',row.get('year','Unknown'))}
            if key.startswith('scene:'):
                scene=next((item for item in self.items if item.get('id')==key[6:]),{})
                metadata['Scene ID']=scene.get('id',key[6:]);metadata['Acquired']=scene.get('properties',{}).get('datetime','Unknown')
            preview=row.get('preview_metadata') or {}
            for label,field in [('Source','source'),('Acquired','acquired'),('Valid preview area (%)','display_valid_percent'),('Cache image','cache_path'),('Metadata file','cache_metadata_path')]:
                if preview.get(field) is not None:metadata[label]=preview[field]
            bands=[v.get('band') for v in preview.get('source_bands',[]) if isinstance(v,dict) and v.get('band')]
            if not bands:bands=[v.get('band') for v in preview.get('rgb_bands',[]) if isinstance(v,dict) and v.get('band')]
            if bands:metadata['RGB bands']=' / '.join(bands)
            if preview:metadata['Preview provenance']=json.dumps(preview,ensure_ascii=False,indent=2)
            if record.get('lineage'):metadata['Lineage']=json.dumps(record['lineage'],ensure_ascii=False)
            context['rasters'].append(dict(label=row.get('label',note),layer_key=key,layer_order=order_map.get(key,9999),path=path,metadata=metadata,bands=(record.get('spectral') or {}).get('bands',{}),display_pixel={'Display RGB (8-bit)':f'{color.red()}, {color.green()}, {color.blue()}','Display alpha':color.alpha()}))
        return context
    def show_identify(self,rows):
        if not getattr(self,'_info_panel',None):
            panel=QWidget();layout=QVBoxLayout(panel);layout.setContentsMargins(5,5,5,5)
            title=QLabel('Info · visible outputs');self.info_title=title;title.setStyleSheet('font-weight:600');layout.addWidget(title)
            self.info_search=QLineEdit();self.info_search.setPlaceholderText('Find a field or value');layout.addWidget(self.info_search)
            self.info_tree=QTreeWidget();self.info_tree.setHeaderLabels(['Field','Value']);self.info_tree.setColumnWidth(0,130);self.info_tree.setSelectionMode(QTreeWidget.ExtendedSelection);layout.addWidget(self.info_tree,1)
            self.info_detail=QPlainTextEdit();self.info_detail.setReadOnly(True);self.info_detail.setMaximumHeight(120);self.info_detail.setPlaceholderText('Select a field to read its full value.');layout.addWidget(self.info_detail)
            buttons=QHBoxLayout();copy=QPushButton('Copy');self.info_copy=copy;copy.clicked.connect(self.copy_identify);buttons.addWidget(copy);clear=QPushButton('Clear');self.info_clear=clear;clear.clicked.connect(lambda:self.info_tree.clear());buttons.addWidget(clear);layout.addLayout(buttons)
            self.info_search.textChanged.connect(self.filter_identify)
            self.info_tree.currentItemChanged.connect(lambda item,old:self.info_detail.setPlainText(item.text(0)+'\n'+item.text(1)) if item else self.info_detail.clear())
            self._info_panel=panel;self.sidebar_tabs.addTab(panel,'Info')
        from .studio_widget import LANGUAGES
        self.info_translate(LANGUAGES[self.language.currentText()])
        self.info_tree.clear();self.info_search.clear();self.info_detail.clear()
        technical={'Preview provenance','Cache image','Metadata file','Layer source','File','Source CSV','Lineage','Source row','Row / column','Resolution','CRS','UTM CRS','target_quantity','vertical_reference','postprocessing','display_kind'}
        for row in rows:
            parent=QTreeWidgetItem(self.info_tree,[row['layer'],'']);details=QTreeWidgetItem(['Technical details',''])
            for key,value in row['attributes'].items():
                target=details if key in technical else parent
                item=QTreeWidgetItem(target,[str(key),str(value) if value is not None else 'Unknown']);item.setToolTip(1,item.text(1) if len(item.text(1))<=160 and '\n' not in item.text(1) else '')
            if details.childCount():parent.addChild(details)
            parent.setExpanded(True);details.setExpanded(False)
        if len(rows)==1 and rows[0]['layer']=='Map location':QTreeWidgetItem(self.info_tree,['No displayed output at this location.',''])
        self._info_panel.show();self.sidebar_tabs.setCurrentWidget(self._info_panel);self._info_dialog=self._info_panel

    def info_translate(self,code):
        from .review_text import text
        self.info_title.setText(text(code,'info'));self.info_copy.setText(text(code,'copy'));self.info_clear.setText(text(code,'clear'));self.info_search.setPlaceholderText(text(code,'find'));self.info_tree.setHeaderLabels([text(code,'field'),text(code,'value')])

    def filter_identify(self,text):
        needle=text.casefold()
        def visit(item,forced=False):
            own=forced or needle in (item.text(0)+' '+item.text(1)).casefold();children=[visit(item.child(i),own) for i in range(item.childCount())];keep=own or any(children);item.setHidden(not keep)
            if needle and children:item.setExpanded(True)
            return keep
        for i in range(self.info_tree.topLevelItemCount()):visit(self.info_tree.topLevelItem(i))

    def copy_identify(self):
        selected=self.info_tree.selectedItems();rows=[]
        def collect(item):
            if item.text(1):rows.append(item.text(0)+'\t'+item.text(1))
            for i in range(item.childCount()):collect(item.child(i))
        for item in selected or [self.info_tree.topLevelItem(i) for i in range(self.info_tree.topLevelItemCount())]:collect(item)
        QApplication.clipboard().setText('\n'.join(rows))
