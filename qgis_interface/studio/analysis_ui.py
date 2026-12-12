"""Validation,QC and shared Profile interface;all calculations run off the GUI thread."""
import json,hashlib,csv,shutil
from pathlib import Path
from .qt_compat import Qt,QTimer
from .qt_compat import QColor
from .qt_compat import QWidget,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QCheckBox,QLineEdit,QDoubleSpinBox,QSpinBox,QTableWidget,QTableWidgetItem,QColorDialog,QScrollArea,QTabWidget,QFileDialog,QDialog,QMenu,QToolButton,QSplitter
from .ui_localization import InterfaceTabWidget as QTabWidget
from .compact_controls import ReadableComboBox
from .datum_controls import DatumCombo
from .analysis_charts import ChartView,DataDialog
from .display_style import action_style
from .analysis_labels import decision_charts,flexible_table
class PointForm(QWidget):
    def __init__(self,parent):
        super().__init__(parent);self.owner=parent;self.source=None;layout=QVBoxLayout(self);layout.setContentsMargins(0,0,0,0);self.file=QLabel('No external observations');self.file.setWordWrap(True);layout.addWidget(self.file);self.field=ReadableComboBox();layout.addWidget(QLabel('Height / depth field · metres'));layout.addWidget(self.field)
        self.x=ReadableComboBox();self.y=ReadableComboBox();self.crs=QLineEdit();self.crs.setPlaceholderText('CSV CRS, e.g. EPSG:4326');self.csv_widgets=[]
        for text,widget in [('X / longitude',self.x),('Y / latitude',self.y),('CSV CRS',self.crs)]:
            label=QLabel(text);layout.addWidget(label);layout.addWidget(widget);self.csv_widgets += [label,widget];label.hide();widget.hide()
        self.convention=ReadableComboBox();self.convention.addItem('Auto · underwater ±depth','auto_underwater');self.convention.addItem('Signed elevation · positive up','elevation');self.convention.addItem('Depth · positive downward','positive_depth');layout.addWidget(self.convention);layout.addWidget(QLabel('Source vertical datum'));self.datum=DatumCombo();layout.addWidget(self.datum);self.confirm=QCheckBox('Confirm datum & metres');layout.addWidget(self.confirm)
    def set_source(self,spec):
        self.source=spec;self.file.setText(Path(spec['path']).name);self.file.setToolTip(spec['path'])
        for combo in (self.field,self.x,self.y):combo.clear();combo.addItems(spec['fields']);combo.setCurrentIndex(-1)
        for widget in self.csv_widgets:widget.setVisible(spec['format']=='CSV')
        self.confirm.setChecked(False)
    def spec(self):
        if not self.source:raise ValueError('Add validation points first')
        if not self.field.currentText() or not self.datum.text() or not self.confirm.isChecked():raise ValueError('Select the height field and source datum,then confirm metre units')
        if self.source['format']=='CSV' and (not self.x.currentText() or not self.y.currentText() or not self.crs.text()):raise ValueError('Choose CSV coordinate fields and CRS')
        from .studio_widget import ROOT
        return {**self.source,'z_field':self.field.currentText(),'x_field':self.x.currentText(),'y_field':self.y.currentText(),'crs':self.crs.text(),'convention':self.convention.currentData(),'vertical_reference':self.datum.text(),'vertical_confirmed':True,'datum_policy':'got410c-v8-amplitudes-to-msl-approx-v1','datum_code':self.datum.text(),'msl_egm2008_approximation':True,'tidal_cache':str(ROOT/'10_User_Projects/_cache/tidal-models/GOT4.10c')}
    def state(self):return {'source':self.source,'field':self.field.currentText(),'x':self.x.currentText(),'y':self.y.currentText(),'crs':self.crs.text(),'convention':self.convention.currentData(),'datum':self.datum.text(),'confirmed':self.confirm.isChecked()}
    def restore(self,state):
        self.source=None;self.file.setText('No external observations')
        for combo in (self.field,self.x,self.y):combo.clear()
        self.crs.clear();self.datum.clear();self.confirm.setChecked(False)
        if not state or not state.get('source'):return
        self.set_source(state['source'])
        for key,widget in [('field',self.field),('x',self.x),('y',self.y)]:widget.setCurrentText(state.get(key,''))
        self.crs.setText(state.get('crs',''));self.convention.setCurrentIndex(max(0,self.convention.findData(state.get('convention'))));self.datum.setText(state.get('datum',''));self.confirm.setChecked(state.get('confirmed',False))

from .export_ui import ExportMixin

class AnalysisMixin(ExportMixin):
    def init_analysis(self,bar):
        self.analysis_result=None;self.quality_result=None;self.profile_result=None;self.profile_geometry=None;self.profile_styles={};self._analysis_inputs={};self._analysis_restoring=False
        self.profile_button=QPushButton('Profile');self.profile_button.setCheckable(True);self.profile_button.toggled.connect(self.profile_tool);bar.addWidget(self.profile_button);self.map.profileDrawn.connect(self.profile_drawn);self.map.toolChanged.connect(self.analysis_tool_changed);self._profile_pending=False;self._profile_layer_fingerprint=None;self._profile_sync=QTimer(self);self._profile_sync.setSingleShot(True);self._profile_sync.timeout.connect(self.sync_profile_layers)
        self.profile_panel=QWidget();layout=QVBoxLayout(self.profile_panel);layout.setContentsMargins(0,3,0,0);tools=QHBoxLayout();tools.addWidget(QLabel('Profile · A–B'));self.profile_offset=QDoubleSpinBox();self.profile_offset.setRange(0,10000);self.profile_offset.setValue(5);self.profile_offset.setSuffix(' m each side');tools.addWidget(self.profile_offset);self.profile_step=QDoubleSpinBox();self.profile_step.setRange(0,10000);self.profile_step.setSpecialValueText('Native pixel spacing');self.profile_step.setSuffix(' m');tools.addWidget(self.profile_step)
        update=QPushButton('Sample');update.clicked.connect(self.sample_profile);tools.addWidget(update);more=QToolButton();more.setText('More');more.setPopupMode(QToolButton.InstantPopup);menu=QMenu(more);menu.addAction('Draw / replace line',lambda:self.profile_tool(True));menu.addAction('Reverse direction',self.reverse_profile);menu.addAction('Clear profile',self.clear_profile);menu.addAction('Profile data table',self.profile_table);menu.addAction('Open containing folder',self.open_profile_folder);more.setMenu(menu);tools.addWidget(more);layout.addLayout(tools)
        self.profile_status=QLabel('Draw a line. Point offset:5 m each side;full corridor10 m.');self.profile_status.setWordWrap(True);layout.addWidget(self.profile_status);self.profile_body=QTabWidget();layout.addWidget(self.profile_body,1);self.profile_style_table=QTableWidget(0,8);self.profile_style_table.setHorizontalHeaderLabels(['Series','Show','Color','Width','Fill','Opacity','Band','Point size']);self.profile_style_table.setMinimumHeight(130);flexible_table(self.profile_style_table);self.profile_body.addTab(self.profile_style_table,'Styles');self.profile_split.addWidget(self.profile_panel);self.profile_panel.hide();self.profile_split.setSizes([650,300]);self.profile_offset.valueChanged.connect(self.update_profile_corridor)
        self.map.layersChanged.connect(self.profile_layers_changed);self.layers_panel.visibilityRequested.connect(self.profile_visibility_requested)
    def analysis_tool_changed(self,mode):
        self.profile_button.blockSignals(True);self.profile_button.setChecked(mode=='profile');self.profile_button.blockSignals(False)
    def build_validation_page(self):
        layout=self.page('Optional external validation and reports. Stage3 can be evaluated without control-point correction.',scrollable=True);self.validation_add=self.button(layout,'Add validation points…',self.add_validation);self.validation_form=PointForm(self);layout.addWidget(self.validation_form);self.validation_form.hide();self.validation_independent=QCheckBox('Independent validation');self.validation_independent.setToolTip('User declaration of independent observations;known source reuse is still reported.');layout.addWidget(self.validation_independent);self.validation_calculate=self.button(layout,'Calculate & review',self.calculate_validation);action_style(self.validation_calculate);self.validation_status=QLabel('Without validation points,a processing report is generated.');self.validation_status.setWordWrap(True);layout.addWidget(self.validation_status);self.refresh_export();layout.addStretch()
        for widget in (self.validation_form.field,self.validation_form.x,self.validation_form.y,self.validation_form.convention,self.validation_form.datum):widget.currentIndexChanged.connect(self.validation_edited)
        self.validation_form.confirm.toggled.connect(self.validation_edited);self.validation_form.crs.textChanged.connect(self.validation_edited);self.validation_independent.toggled.connect(self.validation_edited)
    def validation_edited(self,*args):
        if getattr(self,'_analysis_restoring',False):return
        if self.analysis_result:self.analysis_result['stale']=True;self.refresh_export();self.validation_status.setText('Validation inputs changed;calculate again. Prior outputs retained.');self.map.set_layer_visibility('validation',False)
    def analysis_fingerprint(self):
        data={'area':self.area.wgs84 if self.area else None,'months':self.selected_months(),'threshold':self.threshold.value(),'date':self.point_date_filter(),'atl':(self.atl or {}).get('path'),'processing':self.processing_result,'correction':self.correction_result,'composites':[(r.get('path'),r.get('sha256'),r.get('use',True)) for r in self.composites]}
        if not self.point_data_filter.isChecked():data['point_data_filter']=False
        data['presentation_revision']='bathymetrix-studio-clean-v2'
        return hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest()
    def run_analysis(self,mode,payload):
        if self.job:return
        from .studio_widget import ROOT
        from ...core.studio_adapters.scientific_process import run_processing_isolated as run_processing
        project=self.project;signature=self.analysis_fingerprint();self._active_analysis=dict(mode=mode,payload=payload)
        def work(log,cancel):
            def event(e):
                log.progress(dict(percent=e.get('percent'),label=e.get('label',e.get('phase','Analysis'))))
                if e.get('label'):log(e['label'])
            return run_processing(project,ROOT,log,cancel,dict(analysis_mode=mode,payload=payload,event=event,controller=self._exec_controller,cancel_message='Cancelling analysis;original data are preserved.'))
        def ready(result):
            if result.get('cancelled') or result.get('paused') or self.project!=project or signature!=self.analysis_fingerprint():return
            run=Path(result['run']);record=json.loads((run/'status.json').read_text(encoding='utf-8'))
            if record.get('status')!='complete':return
            info={'run':str(run),'input_fingerprint':signature};self._analysis_inputs[mode]=signature
            if mode in ('validation','report'):
                info['form_signature']=hashlib.sha256(json.dumps(self.validation_form.state(),sort_keys=True).encode()).hexdigest();self.analysis_result=info;self.validation_status.setText(self.validation_summary(record));self.refresh_export();self.show_analysis_record(record,'Validation');self.restore_validation_layer(record)
            elif mode=='quality':self.quality_result=info;self.show_analysis_record(record,'Quality')
            else:self.profile_result=info;self.show_profile_record(record)
            self.save_project(silent=True)
        self.run_job(work,ready,operation='analysis')
    def validation_summary(self,record):
        text=record['role']+'\nN Truth: '+str(record.get('common_count',0))+' common valid pairs'
        if self.correction_candidate and not any(m.get('stage')==4 for m in record.get('maps',[])):text+='\nStage 4 preview is not accepted;Stage 3 only.'
        for audit in record.get('audits',[])[:1]:
            summary=audit.get('conversion_summary',{})
            if summary.get('valid_pairs'):
                low=summary['minimum_shift_m'];high=summary['maximum_shift_m'];text+='\nDatum shift: '+(f'{low:+.4f} m' if low==high else f'{low:+.4f} to {high:+.4f} m')
        return text
    def resume_analysis(self):
        request=getattr(self,'_active_analysis',None)
        if request:self.run_analysis(request['mode'],request['payload'])
    def add_validation(self):
        path,_=QFileDialog.getOpenFileName(self,'Add validation points',str(self.project),'Point files (*.shp *.gpkg *.csv)')
        if not path:return
        try:
            from ...core.studio_adapters.engine import workflow
            from ...core.studio_adapters.control_points import describe,file_identity
            desc=describe(path);self.validation_form.set_source(dict(path=str(Path(path).resolve()),identity=file_identity(path),fields=desc['fields'],format=desc['format'],source_crs=desc['crs']));self.validation_form.show();self.analysis_result=None;self.refresh_export();self.save_project(silent=True)
        except (ValueError,OSError) as error:self.info(str(error))
    def calculate_validation(self):
        reason=self.gate(7)
        if reason:self.info(reason);return
        try:
            correction=self.correction_candidate
            if correction and not (self.correction_result or {}).get('accepted'):
                self.validation_status.setText('Stage 4 preview is not accepted. This comparison includes Stage 3 only;Accept corrected map to include Stage 4.')
            if self.validation_form.source:self.run_analysis('validation',dict(spec=self.validation_form.spec(),independent=self.validation_independent.isChecked()))
            else:self.run_analysis('report',{})
        except (ValueError,OSError) as error:self.info(str(error))
    def point_rows(self):
        if not self.atl:return []
        return [dict(id=str(row[0]),longitude=float(row[1]),latitude=float(row[2]),confidence=float(row[3]),height=self.atl.get('heights',[None]*len(self.atl['longitude']))[row[0]],reference=self.atl.get('height_reference','Unverified'),source_kind='insitu' if self.is_insitu() else 'icesat2') for row in self.accepted()]
    def review_quality(self):
        self.run_analysis('quality',dict(points=self.point_rows(),reference_review=self.index==3))
    def show_analysis_record(self,record,tab_name):
        for index in reversed(range(1,self.analysis_tabs.count())):
            if self.analysis_tabs.tabText(index)==tab_name:widget=self.analysis_tabs.widget(index);self.analysis_tabs.removeTab(index);widget.deleteLater()
        if not record.get('charts'):return
        panel=QWidget();layout=QVBoxLayout(panel);layout.setContentsMargins(3,3,3,3)
        if record.get('reference_review'):
            notice=QLabel(record['review_summary']);notice.setWordWrap(True);notice.setObjectName('reference-quality-scope');layout.addWidget(notice)
        stack=QSplitter(Qt.Vertical);stack.setObjectName('validation-plot-stack');stack.setChildrenCollapsible(False);stack.setHandleWidth(8);layout.addWidget(stack,1)
        choices=decision_charts(record['charts']);fixed=next((c for family,month,c in choices if family.startswith('Stage 3')),None)
        if fixed:
            top=QWidget();top.setObjectName('fixed-stage3-panel');top_box=QVBoxLayout(top);top_box.setContentsMargins(2,2,2,2);top_box.addWidget(QLabel('Stage 3 · Global SDB'));view=ChartView(fixed);view.setObjectName('fixed-stage3-scatter');view.setMinimumHeight(120);view.pointPicked.connect(self.analysis_point);top_box.addWidget(view,1);stack.addWidget(top)
            choices=[v for v in choices if not v[0].startswith('Stage 3')]
        lower=QWidget();lower.setObjectName('switchable-decision-panel');plots=QVBoxLayout(lower);plots.setContentsMargins(2,2,2,2);stack.addWidget(lower);families=list(dict.fromkeys(family for family,month,c in choices))
        if families:
            picker=ReadableComboBox();picker.addItems(families);picker.setObjectName('decision-chart-picker');plots.addWidget(picker);month_picker=ReadableComboBox();month_picker.setObjectName('decision-month-picker');plots.addWidget(month_picker);holder=QWidget();box=QVBoxLayout(holder);box.setContentsMargins(0,0,0,0);plots.addWidget(holder,1)
            def draw():
                while box.count():item=box.takeAt(0);item.widget().deleteLater()
                choice=next((c for family,month,c in choices if family==picker.currentText() and (not month or month==month_picker.currentText())),None)
                if choice:
                    view=ChartView(choice);view.setObjectName('switchable-decision-chart');view.setMinimumHeight(120);view.pointPicked.connect(self.analysis_point);box.addWidget(view)
            def changed():
                month_picker.blockSignals(True);month_picker.clear();months=list(dict.fromkeys(month for family,month,c in choices if family==picker.currentText() and month));month_picker.addItems(months);month_picker.setVisible(bool(months));month_picker.blockSignals(False);draw()
            picker.currentIndexChanged.connect(changed);month_picker.currentIndexChanged.connect(draw)
            preferred=next((i for i,f in enumerate(families) if f.startswith('Stage 4')),families.index('Residuals') if 'Residuals' in families else 0);picker.setCurrentIndex(preferred);changed()
        else:
            empty=QLabel('No accepted Stage 4 or additional diagnostics yet.');empty.setWordWrap(True);plots.addWidget(empty)
        table=QPushButton('Data table');table.clicked.connect(lambda:self.show_analysis_table(record));layout.addWidget(table);self.analysis_tabs.addTab(panel,tab_name);self.analysis_tabs.tabBar().show();self.analysis_tabs.setCurrentWidget(panel)
        stack.setSizes([300,300] if fixed else [600]);stack.setStretchFactor(0,1)
        if fixed:stack.setStretchFactor(1,1)
    def show_analysis_table(self,record):
        rows=record.get('rows',[])
        if not rows and record.get('charts'):rows=json.loads(Path(record['charts'][0]['meta']).read_text(encoding='utf-8')).get('rows',[])
        self._analysis_table=DataDialog(rows,self);self._analysis_table.pointPicked.connect(self.analysis_point);self._analysis_table.show()
    def analysis_point(self,row):
        if row.get('longitude') is not None and row.get('latitude') is not None:self.map._call('setIdentifyLocation',[float(row['longitude']),float(row['latitude'])])
        elif row.get('source_index') is not None and self.atl:
            index=int(row['source_index']);self.map._call('setIdentifyLocation',[self.atl['longitude'][index],self.atl['latitude'][index]])
    def restore_validation_layer(self,record):
        features=[]
        for row in record.get('rows',[]):
            if row.get('longitude') is not None:features.append(dict(type='Feature',geometry=dict(type='Point',coordinates=[row['longitude'],row['latitude']]),properties={k:v for k,v in row.items() if not isinstance(v,(dict,list))}))
        self.map.validation_features=features
        if features:self.map.register_layer('validation','Validation · '+str(len(features))+' points','validation',True,{'description':record['role'],'color':'#237d58'});self.map._call('setValidation',features);self.map.apply_layer_order()
        else:self.map.remove_layer('validation');self.map._call('setValidation',[])
    def checked_analysis(self,info):
        if info.get('stale'):raise ValueError('Analysis needs recalculation after input changes')
        if info.get('form_signature') and info['form_signature']!=hashlib.sha256(json.dumps(self.validation_form.state(),sort_keys=True).encode()).hexdigest():raise ValueError('Validation form changed;calculate again')
        if info.get('input_fingerprint')!=self.analysis_fingerprint():raise ValueError('Inputs changed;calculate the analysis again')
        from ...core.studio_adapters.runtime_paths import is_analysis_path
        folder=Path(info['run']).resolve()
        if not is_analysis_path(self.project,folder):raise ValueError('Analysis outside project')
        record=json.loads((folder/'status.json').read_text(encoding='utf-8'))
        if record.get('status')!='complete':raise ValueError('Analysis is incomplete')
        for path,digest in record.get('source_hashes',{}).items():
            if hashlib.sha256(Path(path).read_bytes()).hexdigest()!=digest:raise ValueError('Analysis source changed')
        for chart in record.get('charts',[]):
            display=chart.get('display')
            if display:
                for key,digest_key in [('path','sha256'),('meta','meta_sha256')]:
                    if hashlib.sha256(Path(display[key]).read_bytes()).hexdigest()!=display[digest_key]:raise ValueError('Display plot changed')
            for key in ('svg','pdf'):
                if chart.get(key) and hashlib.sha256(Path(chart[key]).read_bytes()).hexdigest()!=chart.get(key+'_sha256'):raise ValueError('Vector plot changed')
            if hashlib.sha256(Path(chart['path']).read_bytes()).hexdigest()!=chart['sha256']:raise ValueError('Analysis plot changed')
        if record['kind']=='profile' and (record['coordinates']!=self.profile_geometry or record['offset']!=self.profile_offset.value() or (self.profile_step.value()>0 and record['step']!=self.profile_step.value())):raise ValueError('Profile geometry/spacing/corridor changed;Sample again')
        return record
    def _ensure_profile_height(self):
        if not hasattr(self,'profile_panel'):return
        self.profile_panel.show()
        if not hasattr(self,'profile_split'):return
        sizes=self.profile_split.sizes()
        total=sum(sizes) if sum(sizes)>0 else max(480,self.profile_split.height() or 600)
        if len(sizes)==2 and sizes[1]<220:
            panel_h=max(240,min(360,int(total*0.42)))
            self.profile_split.setSizes([max(180,total-panel_h),panel_h])
    def profile_tool(self,enabled):
        if enabled:
            self._ensure_profile_height();QTimer.singleShot(0,self._ensure_profile_height)
            self.info_button.setChecked(False);self.map._call('beginDraw','profile');self.profile_button.blockSignals(True);self.profile_button.setChecked(True);self.profile_button.blockSignals(False)
        else:
            self.profile_panel.hide();self.map.cancel_drawing()
    def profile_drawn(self,geometry):
        self.profile_geometry=geometry['coordinates'];self._ensure_profile_height();self.profile_button.blockSignals(True);self.profile_button.setChecked(False);self.profile_button.blockSignals(False);self.update_profile_corridor();self.sample_profile()
    def update_profile_corridor(self):
        if not self.profile_geometry or not self.area:return
        from shapely.geometry import LineString,mapping
        from ...core.studio_adapters.domain import _reproject_geom
        line=_reproject_geom(LineString(self.profile_geometry),4326,self.area.epsg);band=_reproject_geom(line.buffer(self.profile_offset.value(),cap_style=1),self.area.epsg,4326);self.map._call('setProfile',dict(type='LineString',coordinates=self.profile_geometry),mapping(band));self.profile_status.setText(f'Offset ≤{self.profile_offset.value():g} m each side · width {2*self.profile_offset.value():g} m. Sample to update.')
    def reverse_profile(self):
        if self.profile_geometry:self.profile_geometry=list(reversed(self.profile_geometry));self.update_profile_corridor();self.sample_profile()
    def clear_profile(self):
        self.profile_geometry=None;self.profile_result=None;self.map._call('setProfile',None,None);self.profile_panel.hide();self.profile_button.setChecked(False)
    def profile_visibility_requested(self,key,visible):
        if visible:self.profile_display_layer(key)
    def profile_display_layer(self,key):
        # An explicit display request must also restore this Profile series.
        # Generic refresh/reorder/reopen events must preserve a deliberate hide.
        row=self.map.layers.get(key,{})
        if not row.get('visible') or row.get('stale_after_reset'):return
        style=self.profile_styles.setdefault(key,{})
        if style.get('visible') is False:
            style['visible']=True
            if self.profile_geometry and self.profile_result:
                self._profile_pending=True;self._profile_sync.start(400)
    def profile_sources(self):
        sources=[]
        for key in self.map.layer_order:
            row=self.map.layers.get(key,{})
            if not row.get('visible') or row.get('stale_after_reset'):continue
            if row.get('kind')=='raster':
                path=row.get('source_path')
                if path and Path(path).is_file() and not key.startswith('scene:'):
                    sources.append(dict(id=key,label=row['label'],kind='raster',path=path,unit='m' if key.startswith(('sdb:','correction:','adjust-preview:')) else 'native',reference=row.get('legend',{}).get('description','Unverified'),band=int(self.profile_styles.get(key,{}).get('band',1))))
            elif key=='points':sources.append(dict(id=key,label=self.source_label(),kind='points',rows=[{**{k:v for k,v in row.items() if k!='confidence'},'sample_weight':1.0} for row in self.point_rows()] if self.is_insitu() else self.point_rows(),unit='m',reference=(self.atl or {}).get('height_reference','Unverified'),identity={self.atl['path']:hashlib.sha256(Path(self.atl['path']).read_bytes()).hexdigest()}))
            elif key=='controls' and self.correction_review:
                ctrl_ref=(self.correction_review.get('datum_conversion') or {}).get('output_reference') or self.correction_review['spec'].get('vertical_reference','EGM2008')
                rows=[dict(id=r['id'],longitude=r['longitude'],latitude=r['latitude'],height=r['control_height'],role='Correction control') for r in self.correction_review['audit']['rows'] if r['status']=='valid'];sources.append(dict(id=key,label='Control points',kind='points',rows=rows,unit='m',reference=ctrl_ref,identity=self.correction_review['spec']['identity']))
            elif key=='validation' and self.analysis_result:
                try:
                    record=self.checked_analysis(self.analysis_result);val_ref=((record.get('audits') or [{}])[0].get('datum_conversion') or {}).get('output_reference') or record['source_spec'].get('vertical_reference','EGM2008')
                    rows=[dict(id=r['id'],longitude=r['longitude'],latitude=r['latitude'],height=r['control_height'],role=record['role']) for r in record['rows'] if r.get('status')=='valid'];sources.append(dict(id=key,label='Validation points',kind='points',rows=rows,unit='m',reference=val_ref,identity=record['source_spec']['identity']))
                except (OSError,ValueError):pass
            elif key in ('study','water','osw','deep'):
                geometry={'study':self.map.geometry,'water':getattr(self.map,'water_geometry',None),'osw':self.map.osw_geometry,'deep':self.map.deep_reference_geometry}[key]
                if geometry:sources.append(dict(id=key,label=row['label'],kind='polygon',geometry=geometry))
        return sources
    def sample_profile(self):
        if not self.profile_geometry or not self.area:self.info('Draw a Profile line in the study CRS first');return
        if self.job:
            self._profile_pending=True;self.profile_status.setText('Waiting for the current task,then sampling the Profile.');return
        sources=self.profile_sources()
        if not sources:self.info('Enable an eligible data layer first');return
        self._profile_pending=False;self._profile_layer_fingerprint=self.layer_fingerprint();self.run_analysis('profile',dict(epsg=self.area.epsg,coordinates=self.profile_geometry,offset=self.profile_offset.value(),step=self.profile_step.value() or None,sources=sources,styles=self.profile_styles))
    def show_profile_record(self,record):
        self._ensure_profile_height();QTimer.singleShot(0,self._ensure_profile_height)
        while self.profile_body.count()>1:widget=self.profile_body.widget(1);self.profile_body.removeTab(1);widget.deleteLater()
        self.profile_style_table.setRowCount(len(record['series']))
        for i,series in enumerate(record['series']):
            key=series['id'];style=self.profile_styles.setdefault(key,{})
            for name,value in dict(visible=True,color=['#167eaf','#d3782b','#6d64a0','#237d58'][i%4],width=1.7,fill=False,opacity=.12,band=1).items():style.setdefault(name,value)
            item=QTableWidgetItem(series['label']);item.setToolTip(series['label']);self.profile_style_table.setItem(i,0,item)
            visible=QCheckBox();visible.setToolTip('Show this series in the Profile');visible.setChecked(style.get('visible',True));visible.toggled.connect(lambda value,k=key:self.set_profile_style(k,'visible',value));self.profile_style_table.setCellWidget(i,1,visible)
            color=QPushButton();color.setStyleSheet('background:'+style['color']);color.clicked.connect(lambda checked=False,k=key,b=color:self.pick_profile_color(k,b));self.profile_style_table.setCellWidget(i,2,color)
            width=QDoubleSpinBox();width.setRange(.1,10);width.setValue(style['width']);width.valueChanged.connect(lambda value,k=key:self.set_profile_style(k,'width',value));self.profile_style_table.setCellWidget(i,3,width)
            fill=QCheckBox();fill.setChecked(style.get('fill',False));fill.setEnabled(series['kind']=='raster');fill.toggled.connect(lambda value,k=key:self.set_profile_style(k,'fill',value));self.profile_style_table.setCellWidget(i,4,fill)
            opacity=QDoubleSpinBox();opacity.setRange(0,1);opacity.setSingleStep(.05);opacity.setValue(style.get('opacity',.12));opacity.valueChanged.connect(lambda value,k=key:self.set_profile_style(k,'opacity',value));self.profile_style_table.setCellWidget(i,5,opacity)
            marker=QSpinBox();marker.setRange(1,200);marker.setValue(int(style.get('marker_size',18)));marker.setEnabled(series['kind']=='points');marker.valueChanged.connect(lambda value,k=key:self.set_profile_style(k,'marker_size',value));self.profile_style_table.setCellWidget(i,7,marker)
            band=QSpinBox();band.setRange(1,30);band.setValue(style.get('band',1));band.setEnabled(series['kind']=='raster');band.valueChanged.connect(lambda value,k=key:self.profile_band(k,value));self.profile_style_table.setCellWidget(i,6,band)
        for chart in record['charts']:
            view=ChartView(chart);view.pointPicked.connect(self.analysis_point);view.positionHovered.connect(self.profile_hover);self.profile_body.addTab(view,chart['title'])
        self.profile_style_table.resizeRowsToContents()
        for row in range(self.profile_style_table.rowCount()):self.profile_style_table.setRowHeight(row,max(44,self.profile_style_table.rowHeight(row)))
        self.profile_style_table.setColumnWidth(0,max(230,self.profile_style_table.columnWidth(0)))
        for column in (3,5,6,7):self.profile_style_table.setColumnWidth(column,max(112,self.profile_style_table.columnWidth(column)))
        if self.profile_body.count()>1:self.profile_body.setCurrentIndex(1)
        self.profile_status.setText(f"Length {record['length_m']:.1f} m · native spacing {record['step']:g} m · offset {record['offset']:g} m each side. Original point values;NoData gaps.")
    def profile_band(self,key,value):self.profile_styles.setdefault(key,{})['band']=value;self.profile_status.setText('Band changed;Sample to read that native band.');self.save_project(silent=True)
    def set_profile_style(self,key,name,value):
        self.profile_styles.setdefault(key,{})[name]=value;self.save_project(silent=True)
        if not hasattr(self,'_profile_style_timer'):self._profile_style_timer=QTimer(self);self._profile_style_timer.setSingleShot(True);self._profile_style_timer.timeout.connect(self.apply_profile_style)
        self._profile_style_timer.start(350)
    def apply_profile_style(self):
        if self.job:
            self._profile_style_timer.start(350);return
        if self.profile_result and not self.profile_result.get('stale'):self.run_analysis('profile_style',dict(run=self.profile_result['run'],styles=self.profile_styles))
    def pick_profile_color(self,key,button):
        color=QColorDialog.getColor(QColor(self.profile_styles[key]['color']),self)
        if color.isValid():button.setStyleSheet('background:'+color.name());self.set_profile_style(key,'color',color.name())
    def profile_hover(self,row):
        self.analysis_point(row)
        if row.get('_profile_distance') is not None and self.profile_geometry and self.area:
            from shapely.geometry import LineString
            from ...core.studio_adapters.domain import _reproject_geom,_transform_xy
            line=_reproject_geom(LineString(self.profile_geometry),4326,self.area.epsg);point=line.interpolate(row['_profile_distance']);lon,lat=_transform_xy(point.x,point.y,self.area.epsg,4326);self.map._call('setIdentifyLocation',[lon,lat])
    def profile_table(self):
        if not self.profile_result:return
        record=self.checked_analysis(self.profile_result);rows=[]
        for series in record['series']:
            for i,(x,y) in enumerate(zip(series['x'],series['y'])):rows.append(dict(Series=series['label'],Distance_m=x,Value=y,Unit=series['unit'],Reference=series['reference'],**(series['records'][i] if series['records'] else {})))
        self._profile_data=DataDialog(rows,self,'Profile native data');self._profile_data.pointPicked.connect(self.profile_hover);self._profile_data.show()
    def open_profile_folder(self):
        if self.profile_result:
            from .qt_compat import QDesktopServices
            from .qt_compat import QUrl
            QDesktopServices.openUrl(QUrl.fromLocalFile(self.profile_result['run']))
    def layer_fingerprint(self):return json.dumps([(key,row.get('visible'),row.get('source_path'),row.get('label')) for key,row in self.map.layers.items()],sort_keys=True)
    def profile_layers_changed(self):
        if self.profile_result and self.profile_geometry and self.layer_fingerprint()!=self._profile_layer_fingerprint:self._profile_pending=True;self._profile_sync.start(400)
    def sync_profile_layers(self):
        if self._profile_pending and not self.job and self.profile_geometry and not self._closing:
            if self.profile_sources():self.sample_profile()
            else:
                while self.profile_body.count()>1:widget=self.profile_body.widget(1);self.profile_body.removeTab(1);widget.deleteLater()
                self._profile_pending=False;self.profile_status.setText('Enable a compatible layer to show its profile.')
    def analysis_guard(self):
        if self._profile_pending:self._profile_sync.start(400)
        if not any((self.analysis_result,self.quality_result,self.profile_result)):return
        if self._analysis_restoring:return
        fingerprint=self.analysis_fingerprint()
        # Each output owns its view. An old Quality/Profile result must not erase
        # a freshly calculated Validation result during job completion callbacks.
        for info,tab in ((self.analysis_result,'Validation'),(self.quality_result,'Quality'),(self.profile_result,'Profile')):
            if not info:continue
            if info.get('input_fingerprint')!=fingerprint:info['stale']=True
            if not info.get('stale'):continue
            if tab=='Profile':self.profile_panel.hide()
            else:self.remove_analysis_view(tab)
            if tab=='Validation':
                self.refresh_export();self.map.remove_layer('validation');self.map._call('setValidation',[])
                self.validation_status.setText('Validation inputs changed;calculate again. Prior outputs retained.')
        if self._profile_pending:self._profile_sync.start(400)
    def analysis_state(self):
        if not hasattr(self,'validation_form'):return None
        return dict(split=self.main_split.sizes(),profile_split=self.profile_split.sizes(),form=self.validation_form.state(),independent=self.validation_independent.isChecked(),result=self.analysis_result,quality=self.quality_result,profile=self.profile_result,geometry=self.profile_geometry,styles=self.profile_styles,offset=self.profile_offset.value(),step=self.profile_step.value())
    def restore_analysis(self,state):
        self._analysis_restoring=True
        self.analysis_result=None;self.quality_result=None;self.profile_result=None;self.profile_geometry=None;self.profile_styles={};self.validation_form.restore(None);self.validation_form.hide();self.validation_independent.setChecked(False);self.refresh_export();self.clear_analysis_views();self.clear_profile()
        if not state:self._analysis_restoring=False;return
        self.validation_form.restore(state.get('form'));self.validation_form.setVisible(bool(self.validation_form.source));self.validation_independent.setChecked(state.get('independent',False));self.profile_geometry=state.get('geometry');self.profile_styles=state.get('styles',{});self.profile_offset.setValue(state.get('offset',5));self.profile_step.setValue(state.get('step',0))
        for key,attribute,tab in [('result','analysis_result','Validation'),('quality','quality_result','Quality'),('profile','profile_result','Profile')]:
            info=state.get(key)
            if not info:continue
            try:
                record=self.checked_analysis(info);setattr(self,attribute,info)
                if key=='profile':self.show_profile_record(record)
                else:self.show_analysis_record(record,tab)
                if key=='result':
                    self.refresh_export();self.restore_validation_layer(record);self.validation_status.setText(self.validation_summary(record))
                    if record.get('presentation',{}).get('paper')!='A4':self.validation_status.setText('Saved report uses an older layout. Calculate & review for the new A4 report and PNG export.')
            except (ValueError,OSError,KeyError):self.log(tab+' sources changed;recalculate to inspect. Prior outputs retained.')
        if state.get('split'):self.main_split.setSizes(state['split'])
        if state.get('profile_split'):self.profile_split.setSizes(state['profile_split'])
        self.update_profile_corridor();self._analysis_restoring=False
    def remove_analysis_view(self,name):
        for i in range(self.analysis_tabs.count()-1,0,-1):
            if self.analysis_tabs.tabText(i)==name:
                widget=self.analysis_tabs.widget(i);self.analysis_tabs.removeTab(i);widget.deleteLater()
        self.analysis_tabs.tabBar().setVisible(True)
    def clear_analysis_views(self):
        while self.analysis_tabs.count()>1:widget=self.analysis_tabs.widget(1);self.analysis_tabs.removeTab(1);widget.deleteLater()
        self.analysis_tabs.tabBar().setVisible(True);self.map.remove_layer('validation');self.map._call('setValidation',[])
    def invalidate_analysis_after_reset(self,step):
        if step<=7:self.analysis_result=None;self.quality_result=None;self.profile_result=None;self.refresh_export();self.clear_analysis_views();self.profile_panel.hide()
        if step==7:self.validation_form.restore(None);self.validation_form.hide();self.validation_status.setText('Reports and validation reset.')
