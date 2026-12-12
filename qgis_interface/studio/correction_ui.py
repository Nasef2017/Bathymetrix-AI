"""Optional Step7 external-control correction;explicit review,Preview andAccept."""
from ...core.studio_adapters.runtime_paths import project_path
import json,hashlib
from pathlib import Path
from .analysis_labels import caption,flexible_table
from .qt_compat import Qt,QUrl,QTimer,QAbstractTableModel
from .qt_compat import QImage,QDesktopServices,QTextOption
from .qt_compat import QLabel,QComboBox,QCheckBox,QLineEdit,QFileDialog,QDialog,QVBoxLayout,QTableView,QPushButton,QSizePolicy,QToolButton,QPlainTextEdit,QMenu,QWidget,QHBoxLayout
from .ui_localization import InterfaceComboBox as QComboBox
from .display_style import action_style
from .compact_controls import ReadableComboBox as QComboBox

class PairModel(QAbstractTableModel):
    fields=['id','status','reason','source_value','source_height','source_datum','datum_shift_m','control_height','target_datum','map_height','residual_m','conversion_route','row','column']
    def __init__(self,rows,parent=None):super().__init__(parent);self.rows=rows
    def rowCount(self,parent=None):return len(self.rows)
    def columnCount(self,parent=None):return len(self.fields)
    def headerData(self,section,orientation,role=Qt.DisplayRole):return caption(self.fields[section]) if role==Qt.DisplayRole and orientation==Qt.Horizontal else None
    def data(self,index,role=Qt.DisplayRole):
        if index.isValid() and role==Qt.DisplayRole:return str(self.rows[index.row()].get(self.fields[index.column()],''))

def identity(value):return hashlib.sha256(json.dumps(value,sort_keys=True,allow_nan=False).encode()).hexdigest()

class CorrectionMixin:
    def build_correction_page(self):
        self.correction_source_spec=None;self.correction_review=None;self.correction_candidate=None;self.correction_result=None
        p=self.page('Optional control-point correction. Choose a final Stage3 map, add real control points, review points, then Run correction and Accept. No spatial Median, slope filter or gap filling runs here.',scrollable=True)
        self.correction_intro=p.itemAt(0).widget()
        p.addWidget(QLabel('SDB baseline'))
        self.correction_source=QComboBox();p.addWidget(self.correction_source)
        self.control_add=self.button(p,'Add control points…',self.add_control_points)
        input_start=p.count()
        self.control_file=QLabel('No control-point file.');self.control_file.setWordWrap(True);p.addWidget(self.control_file)
        p.addWidget(QLabel('Control height/depth field · metres'));self.control_field=QComboBox();self.control_field.setPlaceholderText('Choose the height/depth field');p.addWidget(self.control_field)
        self.control_x=QComboBox();self.control_y=QComboBox();self.control_crs=QLineEdit();self.control_crs.setPlaceholderText('CSV CRS,e.g.EPSG:4326')
        self.csv_labels=[]
        for label,widget in [('CSV X / longitude',self.control_x),('CSV Y / latitude',self.control_y),('CSV coordinate reference system',self.control_crs)]:
            text=QLabel(label);p.addWidget(text);p.addWidget(widget);self.csv_labels.extend([text,widget]);text.hide();widget.hide()
        self.control_convention=QComboBox();self.control_convention.addItem('Auto · underwater points (±depth accepted)','auto_underwater');self.control_convention.addItem('Elevation · below reference is negative (−12)','elevation');self.control_convention.addItem('Depth · below reference is positive (+12)','positive_depth');p.addWidget(self.control_convention)
        self.control_sign_hint=QLabel('Elevation:−12 m andDepth:+12 m both mean12 m below the selected reference.');self.control_sign_hint.setWordWrap(True);p.addWidget(self.control_sign_hint)
        p.addWidget(QLabel('Source vertical datum'))
        from .datum_controls import DatumCombo
        self.control_reference=DatumCombo();p.addWidget(self.control_reference)
        self.control_datum_note=QLabel('Choose the datum recorded for your control points. Its name cannot be inferred from positive or negative values.');self.control_datum_note.setWordWrap(True);p.addWidget(self.control_datum_note)
        self.control_same_reference=QCheckBox('Confirm datum & metres');self.control_same_reference.setToolTip('Confirm that the declared source vertical datum is correct and the input height/depth values are in metres.');p.addWidget(self.control_same_reference)
        self.correction_reference=QLabel();self.correction_reference.setWordWrap(True);p.addWidget(self.correction_reference)
        input_end=p.count()
        self.control_input_widgets=[p.itemAt(i).widget() for i in range(input_start,input_end)]
        self.control_data_toggle=QToolButton();self.control_data_toggle.setText('Control data');self.control_data_toggle.setCheckable(True);self.control_data_toggle.setChecked(True);self.control_data_toggle.setToolButtonStyle(Qt.ToolButtonTextBesideIcon);self.control_data_toggle.setArrowType(Qt.DownArrow);p.insertWidget(input_start,self.control_data_toggle);self.control_data_toggle.toggled.connect(self.toggle_control_inputs)
        self.correction_methods_toggle=QToolButton();self.correction_methods_toggle.setText('Correction methods');self.correction_methods_toggle.setCheckable(True);self.correction_methods_toggle.setToolButtonStyle(Qt.ToolButtonTextBesideIcon);self.correction_methods_toggle.setArrowType(Qt.RightArrow);p.addWidget(self.correction_methods_toggle)
        self.correction_mean=QCheckBox('Mean Vertical Shift');self.correction_mean.setChecked(True);p.addWidget(self.correction_mean)
        self.correction_spatial=QCheckBox('Spatial correction · GPR / RBF');self.correction_spatial.setChecked(True);p.addWidget(self.correction_spatial)
        self.correction_mean.hide();self.correction_spatial.hide();self.correction_methods_toggle.toggled.connect(self.toggle_correction_methods)
        self.correction_review_button=self.button(p,'Review control points',self.review_control_points)
        self.control_status=QLabel('Review the points against the selected map.');self.control_status.setWordWrap(True);p.addWidget(self.control_status);self.datum_shift_label=QLabel('');self.datum_shift_label.setWordWrap(True);p.addWidget(self.datum_shift_label)
        self.control_pairs=self.button(p,'View matched points',self.view_control_pairs);self.control_pairs.setEnabled(False);self.control_pairs.hide()
        self.correction_preview=self.button(p,'Run correction',self.preview_correction);action_style(self.correction_preview);self.correction_preview.setEnabled(False)
        self.correction_accept=self.button(p,'Accept corrected map',self.accept_correction);action_style(self.correction_accept);self.correction_accept.setEnabled(False)
        self.correction_outputs=QComboBox();self.correction_outputs.setPlaceholderText("Select a result to display");self.correction_outputs.activated.connect(lambda index:self.preview_correction_output());p.addWidget(self.correction_outputs)
        self.correction_map_button=self.button(p,'Preview selected output',self.preview_correction_output);self.correction_map_button.hide()
        self.correction_path=QPlainTextEdit();self.correction_path.setReadOnly(True);self.correction_path.setMaximumHeight(90);self.correction_path.setWordWrapMode(QTextOption.WrapAnywhere);p.addWidget(self.correction_path);self.correction_path.hide()
        self.correction_folder_button=self.button(p,'Open correction folder',self.open_correction_folder);self.correction_folder_button.hide()
        self.correction_more=QToolButton();self.correction_more.setText('More');self.correction_more.setPopupMode(QToolButton.InstantPopup);self.correction_more.setMinimumHeight(32);self.correction_menu=QMenu(self.correction_more);self.correction_more.setMenu(self.correction_menu);self.correction_pairs_action=self.correction_menu.addAction(self.control_pairs.text(),self.view_control_pairs);self.correction_folder_action=self.correction_menu.addAction(self.correction_folder_button.text(),self.open_correction_folder);self.correction_menu.aboutToShow.connect(self.update_correction_menu);p.addWidget(self.correction_more)
        note=QLabel('Control points calibrate the map;they are not independent validation. GPR between/away from points is an estimated surface. All valid pairs are used;large point sets can be slow.');note.setWordWrap(True);p.addWidget(note);p.addStretch()
        scroll=self.pages.widget(6);scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        for label in scroll.widget().findChildren(QLabel):label.setWordWrap(True);label.setMinimumWidth(0);label.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        for combo in scroll.widget().findChildren(QComboBox):combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon);combo.setMinimumContentsLength(12)
        for button in scroll.widget().findChildren(QPushButton):button.setMinimumHeight(36)
        for widget in (self.correction_source,self.control_field,self.control_x,self.control_y,self.control_convention):widget.currentIndexChanged.connect(self.correction_edited)
        for widget in (self.control_crs,self.control_reference):widget.textChanged.connect(self.correction_edited)
        for widget in (self.control_same_reference,self.correction_mean,self.correction_spatial):widget.toggled.connect(self.correction_edited)

    def review_label(self,key):
        from .studio_widget import LANGUAGES
        from .review_text import text
        return text(LANGUAGES[self.language.currentText()],key)

    def correction_translate(self,code):
        if not hasattr(self,'control_add'):return
        from .review_text import text
        for widget,key in [(self.correction_intro,'intro'),(self.control_add,'add'),(self.correction_review_button,'review'),(self.control_pairs,'pairs'),(self.correction_preview,'preview'),(self.correction_accept,'accepted' if (self.correction_result or {}).get('accepted') and not self.correction_candidate else 'accept'),(self.correction_map_button,'show'),(self.correction_folder_button,'folder'),(self.correction_mean,'mean'),(self.correction_spatial,'spatial'),(self.control_same_reference,'confirm'),(self.control_data_toggle,'data')]:widget.setText(text(code,key))
        self.control_data_toggle.setToolTip(text(code,'data'))
        self.correction_more.setText(text(code,'more'));self.correction_methods_toggle.setText(text(code,'methods'));self.update_correction_menu()

    def toggle_correction_methods(self,expanded):
        self.correction_methods_toggle.setArrowType(Qt.DownArrow if expanded else Qt.RightArrow)
        self.correction_mean.setVisible(expanded);self.correction_spatial.setVisible(expanded)
    def update_correction_menu(self):
        self.correction_pairs_action.setText(self.control_pairs.text());self.correction_pairs_action.setEnabled(self.control_pairs.isEnabled())
        self.correction_folder_action.setText(self.correction_folder_button.text());self.correction_folder_action.setEnabled(bool(self.correction_candidate or self.correction_result))

    def toggle_control_inputs(self,expanded):
        self.control_data_toggle.setArrowType(Qt.DownArrow if expanded else Qt.RightArrow)
        for widget in self.control_input_widgets:widget.setVisible(expanded and (widget not in self.csv_labels or (self.correction_source_spec or {}).get('format')=='CSV'))

    def correction_form(self):
        return {'source':self.correction_source.currentData(),'controls':self.correction_source_spec,'z_field':self.control_field.currentText(),'x_field':self.control_x.currentText(),'y_field':self.control_y.currentText(),'crs':self.control_crs.text().strip(),'convention':self.control_convention.currentData(),'vertical_reference':self.control_reference.text().strip(),'vertical_confirmed':self.control_same_reference.isChecked(),'datum_policy':'got410c-v8-amplitudes-to-msl-approx-v1','conversion_revision':'explicit-identity-and-route-v2','mean_shift':self.correction_mean.isChecked(),'spatial':self.correction_spatial.isChecked()}
    def correction_state(self):
        return {'inputs':self.correction_form(),'review':self.correction_review,'result':self.correction_result,'candidate':self.correction_candidate}
    def correction_spec(self):
        if not self.correction_source_spec:raise ValueError('Add control points first')
        form=self.correction_form();spec={**self.correction_source_spec,**{key:form[key] for key in ('z_field','x_field','y_field','crs','convention','vertical_reference','vertical_confirmed')}}
        missing=[]
        for key,label in [('z_field','Select the height/depth attribute field'),('convention','Choose signed elevation or positive-downward depth'),('vertical_reference','Choose the source vertical datum'),('vertical_confirmed','Confirm the source datum and metre units')]:
            if not spec[key]:missing.append(label)
        if missing:
            self.control_data_toggle.setChecked(True)
            raise ValueError('Complete these inputs:\n• '+'\n• '.join(missing))
        from .studio_widget import ROOT
        spec.update(datum_policy='got410c-v8-amplitudes-to-msl-approx-v1',datum_code=spec['vertical_reference'],msl_egm2008_approximation=True,tidal_cache=str(ROOT/'10_User_Projects/_cache/tidal-models/GOT4.10c'))
        if spec.get('format')=='CSV' and (not spec['crs'] or not spec['x_field'] or not spec['y_field']):raise ValueError('Choose CSV coordinate fields andCRS')
        return spec
    def correction_edited(self,*args):
        if getattr(self,'_restoring_correction',False):return
        self.update_control_sign_hint()
        self.update_control_datum_hint()
        self.correction_candidate=None;self.correction_review=None;self.datum_shift_label.clear();self.correction_accept.setEnabled(False);self.correction_preview.setEnabled(False);self.control_pairs.setEnabled(False);self.control_status.setText('Settings changed;review control points again.')
        for key,row in list(self.map.layers.items()):
            if key.startswith(('correction:','correction-preview:')) or key=='controls':self.map.set_layer_visibility(key,False)
        if self.correction_result:self.correction_result['accepted']=False
        self.correction_outputs.clear();self.correction_accept.setText(self.review_label('accept'));action_style(self.correction_accept)
    def update_control_datum_hint(self):
        datum=self.control_reference.text()
        if datum=='EGM2008':note='EGM2008 → EGM2008: same vertical reference; no datum shift or tide model is needed.'
        elif datum=='MSL':note='MSL: Mean Sea Level datum selected. No GOT4.10c tidal shift or EGM2008 geoid transformation is computed.'
        elif datum:note='Model estimate · '+datum+' → MSL: estimated using V8 GOT4.10c offsets at each location. Model downloads once and stays cached; no EGM2008 geoid transformation is computed.'
        else:note='Choose the datum recorded for your control points. Its name cannot be inferred from positive or negative values.'
        self.control_datum_note.setText(note)

    def update_control_sign_hint(self):
        if not hasattr(self,'control_sign_hint'):return
        values=((self.correction_source_spec or {}).get('samples') or {}).get(self.control_field.currentText(),[])
        mode=self.control_convention.currentData();examples=[]
        for value in values[:3]:
            try:
                number=float(value);examples.append(f'{number:g} → {(-abs(number) if mode=="auto_underwater" else -number if mode=="positive_depth" else number):g} m')
            except (ValueError,TypeError):pass
        self.control_sign_hint.setText('Input → signed elevation: '+', '.join(examples) if examples and mode else 'Elevation:−12 m andDepth:+12 m both mean12 m below the selected reference.')

    def refresh_correction_sources(self):
        previous=self.correction_source.currentData();self.correction_source.blockSignals(True);self.correction_source.clear()
        if self.processing_result and '5' not in self._reset_stale:
            try:
                _,record=self._processing_record(self.processing_result['run']);self.correction_source.addItem('Global SDB · accepted Combined Median',record['combined_raster'])
                for row in record['outputs']:self.correction_source.addItem(row['image_id'].split(':')[0]+' · final monthly SDB',row['filtered_raster'])
            except (OSError,ValueError,KeyError):pass
        index=self.correction_source.findData(previous);self.correction_source.setCurrentIndex(max(0,index));self.correction_source.blockSignals(False)
        if previous and previous!=self.correction_source.currentData() and not getattr(self,'_restoring_correction',False):self.correction_edited()
        path=self.correction_source.currentData()
        if path:
            try:
                import rasterio
                with rasterio.open(path) as src:self.correction_reference.setText('SDB reference: '+src.tags().get('vertical_reference','Unknown')+' · signed elevation (m).')
            except (OSError,ValueError):self.correction_reference.setText('SDB reference unavailable.')
    def add_control_points(self):
        if self.job:return
        path,_=QFileDialog.getOpenFileName(self,'Add control points',str(self.project),'Point files (*.shp *.gpkg *.csv);;All files (*)')
        if not path:return
        try:
            from ...core.studio_adapters.mask_process import run_isolated
            spec=run_isolated('control_describe',{'path':path})
            self.set_control_file(spec);self.correction_edited();self.save_project(silent=True)
        except (OSError,ValueError,KeyError,RuntimeError) as error:self.info(str(error))
    def set_control_file(self,spec):
        self.correction_source_spec=spec;self.control_file.setText('Source: '+Path(spec['path']).name);self.control_file.setToolTip(spec['path']);self.control_data_toggle.setChecked(True);fields=spec['fields']
        for combo in (self.control_field,self.control_x,self.control_y):combo.blockSignals(True);combo.clear();combo.addItems(fields);combo.setCurrentIndex(-1);combo.blockSignals(False)
        for widget in self.csv_labels:widget.setVisible(spec['format']=='CSV')
        self.control_same_reference.setChecked(False)
        if not getattr(self,'_restoring_correction',False):self.control_convention.setCurrentIndex(self.control_convention.findData('auto_underwater'))
    def review_control_points(self):
        if self.job:return
        reason=self.gate(6)
        if reason:self.info(reason);return
        try:
            spec=self.correction_spec();source=self.correction_source.currentData()
            if not source:raise ValueError('Choose a final SDB map')
        except (OSError,ValueError,KeyError) as error:self.info(str(error));return
        form=identity(self.correction_form());project=self.project;stage3_run=self.processing_result['run']
        def work(log,cancel):
            from ...core.studio_adapters.mask_process import run_isolated
            log('Reviewing external control points against the selected SDB map.')
            return run_isolated('control_review',{'project':str(project),'source':str(source),'stage3_run':str(stage3_run),'spec':spec},log,cancel)
        def ready(payload):
            if self.project!=project or form!=identity(self.correction_form()):return
            snapshot=payload['snapshot'];audit=payload['audit']
            self.correction_review={'audit':audit,'spec':spec,'baseline':snapshot,'form_signature':form,'identity':identity(audit)};self.control_pairs.setEnabled(True)
            self.control_status.setText(f"Valid pairs:{audit['valid']:,}/{audit['total']:,} · "+', '.join(k+':'+str(v) for k,v in audit['counts'].items() if k!='valid'))
            self.control_status.setText(self.control_status.text()+('\nAt least5 valid pairs are required.' if audit['valid']<5 else ''))
            signs=audit.get('sign_normalization',{})
            if signs.get('mode')=='auto_underwater':
                summary=f"Auto signs:{signs.get('positive_input_count',0)} positive depths → negative;{signs.get('negative_input_count',0)} negative heights retained.";self.control_status.setText(self.control_status.text()+'\n'+summary);self.log(summary)
            self.correction_preview.setEnabled(audit['valid']>=5);self.control_data_toggle.setChecked(False);self.restore_control_layer();conversion=audit.get('datum_conversion',{});summary=audit.get('conversion_summary',{});self.log('Vertical datum: '+conversion.get('summary',conversion.get('route','')));self.control_status.setText(self.control_status.text()+'\n'+conversion.get('route',''));
            if summary.get('valid_pairs'):self.log(f"Datum shift applied once: {summary['minimum_shift_m']:+.3f} to {summary['maximum_shift_m']:+.3f} m;original → signed elevation → datum shift → matched value.");
            self.update_datum_shift_label();self.log(f"Control-point review:{audit['valid']:,}valid pairs;all retained for correction.No subsampling.");self.save_project(silent=True)
        self.run_job(work,ready,operation='control_review')
    def restore_control_layer(self):
        if not self.correction_review:return
        features=[]
        for row in self.correction_review['audit']['rows']:
            if row.get('status')=='valid':features.append({'type':'Feature','geometry':{'type':'Point','coordinates':[row['longitude'],row['latitude']]},'properties':{k:row.get(k) for k in ('id','control_height','map_height','residual_m','status')}})
        if 'controls' in self.map.layers:self.map.layers['controls'].pop('stale_after_reset',None)
        self.map.set_controls(features)
    def view_control_pairs(self):
        if not self.correction_review:return
        dialog=QDialog(self);dialog.setWindowTitle('Control-point matching · all records');dialog.resize(900,500);layout=QVBoxLayout(dialog);table=QTableView();table.setModel(PairModel(self.correction_review['audit']['rows'],table));flexible_table(table);layout.addWidget(table);button=QPushButton('Close');button.clicked.connect(dialog.close);layout.addWidget(button);self._control_pairs_dialog=dialog;dialog.show()
    def preview_correction(self):
        if self.job:return
        review=self.correction_review
        if not review or review['form_signature']!=identity(self.correction_form()):self.info('Review current control points/settings first');return
        if not(self.correction_mean.isChecked() or self.correction_spatial.isChecked()):self.info('Enable Mean Shift,Spatial correction,or both');return
        self._active_correction_request={'baseline':review['baseline'],'controls':review['spec'],'review_identity':review['identity'],'mean_shift':self.correction_mean.isChecked(),'spatial':self.correction_spatial.isChecked()}
        from ...core.studio_adapters.scientific_process import run_processing_isolated as run_processing
        from .studio_widget import ROOT
        request=dict(self._active_correction_request);form=identity(self.correction_form());project=self.project
        def event(e):
            labels={'control_review':'Verifying control points','mean_shift':'Mean Vertical Shift','tidal_download':'Downloading NASA GOT4.10c','tidal_prepare':'Preparing cached tide model','gpr_fit':'Fitting GPR with all valid control points','gpr_ready':'Spatial model ready','correction_map':'Producing additive correction maps','complete':'Correction complete'}
            label=labels.get(e['phase'],e['phase']);log.progress({'stage3':True,'percent':e.get('percent'),'label':label})
            if e['phase']!='correction_map':log(label+(f" · {e['points']:,}points" if 'points' in e else '')+(f" · offset {e['offset_m']:+.4f}m" if 'offset_m' in e else ''))
        def work(job_log,cancel):
            nonlocal log
            log=job_log
            return run_processing(project,ROOT,log,cancel,dict(mode='correction',use_osw=self.processing_result.get('used_osw',False),use_water=self.processing_result.get('used_water',False),**request,event=event,controller=self._exec_controller,cancel_message='Cancelling correction;original SDB is retained.'))
        log=None
        def ready(result):
            if result.get('cancelled') or result.get('paused'):return
            if form!=identity(self.correction_form()) or project!=self.project:return
            status=self.correction_record(result['run']);self.correction_candidate={'run':result['run'],'form_signature':form,'accepted':False};self.fill_correction_outputs(status);self.correction_accept.setText(self.review_label('accept'));action_style(self.correction_accept);self.correction_accept.setEnabled(True);self.control_status.setText('Correction ready on map. Review the result, then click Accept corrected map. No postfilters run in Step 7.');self.save_project(silent=True)
            QTimer.singleShot(50,self.preview_correction_output)
        self.correction_accept.setEnabled(False);self.run_job(work,ready,operation='spatial_correction',on_error=lambda message:self.control_status.setText('Correction failed. Original SDB is retained.'))
    def correction_record(self,run):
        from ...core.studio_adapters.runtime_paths import is_stage4_path
        folder=Path(run).resolve()
        if not is_stage4_path(self.project,folder):raise ValueError('Correction result outside this project')
        status=json.loads((folder/'status.json').read_text(encoding='utf-8'))
        if status.get('status')!='complete':raise ValueError('Incomplete correction result')
        from ...core.studio_adapters.spatial_correction import sha
        for row in status['artifacts']:
            path=Path(row['path']).resolve()
            if not path.is_relative_to(folder) or not path.is_file() or sha(path)!=row['sha256']:raise ValueError('Correction artifact changed or missing')
        return status
    def fill_correction_outputs(self,status):
        self.correction_outputs.clear();self.correction_outputs.addItem('Original SDB · before correction',{'path':status['baseline']['raster'],'label':'Original SDB','kind':'original'})
        for artifact in status['artifacts']:self.correction_outputs.addItem(artifact['label'],artifact)
        index=next((i for i in range(self.correction_outputs.count()) if self.correction_outputs.itemData(i).get('kind')=='corrected'),0);self.correction_outputs.setCurrentIndex(index)
    def accept_correction(self):
        if self.job or not self.correction_candidate:return
        if self.correction_candidate['form_signature']!=identity(self.correction_form()):self.info('Settings changed;Preview again');return
        try:
            status=self.correction_record(self.correction_candidate['run'])
            from ...core.studio_adapters.spatial_correction import verify_snapshot
            verify_snapshot(self.project,status['baseline'],status['controls'])
        except (OSError,ValueError,KeyError) as error:self.info(str(error));return
        for key in list(self.map.layers):
            if key.startswith('correction-preview:'):self.map.remove_layer(key)
        self.correction_result={**self.correction_candidate,'accepted':True};self.correction_candidate=None;self.clear_reset_stale(6);self.correction_accept.setText(self.review_label('accepted'));self.correction_accept.setEnabled(False);self.correction_accept.setStyleSheet('background:white;color:#20344c');self.log('Corrected SDB accepted.Original Stage3 SDB retained;no Stage7Median/slope/fill.');self.save_project(silent=True);self.preview_correction_output()
    def preview_correction_output(self):
        if self.job or not self.area:return
        artifact=self.correction_outputs.currentData()
        if not artifact:return
        source=self.correction_candidate or self.correction_result
        if not source:return
        try:status=self.correction_record(source['run'])
        except (OSError,ValueError,KeyError) as error:self.info(str(error));return
        from ...core.studio_adapters.preview_process import render_depth
        path=artifact['path'];accepted=bool((self.correction_result or {}).get('accepted') and source['run']==self.correction_result['run']);self.correction_path.setPlainText(('ACCEPTED · ' if accepted else 'PREVIEW · ')+artifact['label']+'\n'+path);self.correction_outputs.setToolTip(self.correction_path.toPlainText())
        def ready(result):
            image=QImage(result['rgba'],result['width'],result['height'],result['width']*4,QImage.Format_RGBA8888).copy();surface=result['tags'].get('display_kind')=='correction_m';caption=artifact['label']+' · m · '+Path(path).name
            self.map.set_overlay(image,result['bounds'],caption,layer_id=('correction:' if accepted else 'correction-preview:')+path,legend={'description':caption,'minimum':-max(abs(result['minimum']),abs(result['maximum'])) if surface else result['minimum'],'maximum':max(abs(result['minimum']),abs(result['maximum'])) if surface else result['maximum'],'color':'qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #d73027,stop:.5 white,stop:1 #2166ac)' if surface else '#2171b5'})
            self.map.layers[self.map.active_raster]['source_path']=path;self.profile_display_layer(self.map.active_raster);self.map_status.setText(caption+f" · Min{result['minimum']:.3f},Max{result['maximum']:.3f}")
        self.run_job(lambda log,cancel:render_depth(path,self.area,cancelled=cancel),ready,operation='correction_preview')
    def open_correction_folder(self):
        source=self.correction_candidate or self.correction_result
        if source:QDesktopServices.openUrl(QUrl.fromLocalFile(source['run']))
    def resume_correction(self):self.preview_correction()
    def restore_correction(self,state):
        state=state or {};form=state.get('inputs',{});self._restoring_correction=True
        try:
            self.correction_source_spec=None;self.correction_review=None;self.correction_candidate=None;self.correction_result=None;self.correction_outputs.clear();self.control_field.clear();self.control_x.clear();self.control_y.clear();self.control_file.setText('No control-point file.');self.correction_path.clear();self.control_pairs.setEnabled(False);self.correction_preview.setEnabled(False);self.correction_accept.setEnabled(False);self.correction_accept.setText(self.review_label('accept'));action_style(self.correction_accept)
            for widget in self.csv_labels:widget.hide()
            self.refresh_correction_sources();spec=form.get('controls')
            if spec:self.set_control_file(spec)
            for key,combo in [('source',self.correction_source),('z_field',self.control_field),('x_field',self.control_x),('y_field',self.control_y)]:
                index=combo.findData(form.get(key)) if key=='source' else combo.findText(form.get(key,''));combo.setCurrentIndex(index)
            self.control_crs.setText(form.get('crs',''));self.control_convention.setCurrentIndex(max(0,self.control_convention.findData(form.get('convention'))));self.control_reference.setText(form.get('vertical_reference',''));self.control_same_reference.setChecked(bool(form.get('vertical_confirmed')));self.correction_mean.setChecked(form.get('mean_shift',True));self.correction_spatial.setChecked(form.get('spatial',True));self.correction_review=state.get('review');self.correction_result=state.get('result');self.correction_candidate=state.get('candidate')
        finally:self._restoring_correction=False
        if self.correction_review and self.correction_review['form_signature']==identity(self.correction_form()):
            self.control_pairs.setEnabled(True);self.correction_preview.setEnabled(self.correction_review['audit']['valid']>=5);self.restore_control_layer();self.control_status.setText(f"Saved control review:{self.correction_review['audit']['valid']:,}valid pairs.Reverify sources on Preview.")
        self.update_control_datum_hint()
        if self.correction_result and self.correction_result.get('accepted') and self.correction_result.get('form_signature')!=identity(self.correction_form()):self.correction_result['accepted']=False;self.control_status.setText('Select the source datum and review again for the updated conversion policy. Prior files are retained.')
        if self.correction_result and self.correction_result.get('accepted') and '6' not in self._reset_stale:
            try:
                status=self.correction_record(self.correction_result['run'])
                from ...core.studio_adapters.spatial_correction import verify_snapshot
                verify_snapshot(self.project,status['baseline'],status['controls'])
                self.fill_correction_outputs(status);self.correction_accept.setText(self.review_label('accepted'));self.correction_accept.setEnabled(False)
            except (OSError,ValueError,KeyError):
                self.correction_result['accepted']=False;self.control_status.setText('Saved correction sources changed or unavailable;review again.Original files retained.')
                for key in list(self.map.layers):
                    if key.startswith('correction:'):self.map.layers[key]['stale_after_reset']=True;self.map.set_layer_visibility(key,False)

        self.restore_correction_candidate();self.update_datum_shift_label()
    def update_datum_shift_label(self):
        summary=((self.correction_review or {}).get('audit') or {}).get('conversion_summary',{})
        if not summary.get('valid_pairs'):self.datum_shift_label.clear();return
        low=summary['minimum_shift_m'];high=summary['maximum_shift_m'];value=f'{low:+.4f} m' if low==high else f'{low:+.4f} to {high:+.4f} m'
        self.datum_shift_label.setText('Datum shift: '+value+'\nApplied once to signed control elevations.')
        self.datum_shift_label.setToolTip('This is the vertical-reference conversion,not the Mean SDB correction.')
    def restore_correction_candidate(self):
        if (self.correction_result or {}).get('accepted'):return
        review=self.correction_review
        if not review or review.get('form_signature')!=identity(self.correction_form()):self.correction_candidate=None;return
        from ...core.studio_adapters.spatial_correction import verify_snapshot
        candidate=self.correction_candidate
        try:
            if candidate:
                if candidate.get('form_signature')!=identity(self.correction_form()):raise ValueError('Candidate settings changed')
                status=self.correction_record(candidate['run']);verify_snapshot(self.project,status['baseline'],status['controls'])
                if status.get('review_identity')!=review['identity']:raise ValueError('Candidate control review changed')
            else:
                matches=[]
                candidates=[project_path(self.project, 'Aggregated_Results/Phase_04_Adaptive_Refinement/status.json'), *list((self.project/'derived/stage4').glob('*/status.json'))]
                for path in candidates:
                    if not path.is_file():continue
                    try:
                        record=json.loads(path.read_text(encoding='utf-8'))
                        if record.get('review_identity')!=review['identity']:continue
                        record=self.correction_record(str(path.parent));verify_snapshot(self.project,record['baseline'],record['controls']);matches.append((path.parent,record))
                    except (ValueError,OSError,KeyError):continue
                if len(matches)!=1:return
                path,status=matches[0];candidate={'run':str(path),'form_signature':identity(self.correction_form()),'accepted':False}
            self.correction_candidate=candidate;self.fill_correction_outputs(status);self.correction_accept.setText(self.review_label('accept'));self.correction_accept.setEnabled(True);self.control_status.setText('Stage 4 preview restored. Accept corrected map to include it in validation.');action_style(self.correction_accept)
        except (OSError,ValueError,KeyError):self.correction_candidate=None;self.control_status.setText('Saved preview changed;review and preview again. Original files retained.')
