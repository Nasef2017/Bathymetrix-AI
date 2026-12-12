"""Minimal Stage3 page and result preview;scientific work stays in subprocess."""
import hashlib,json,os,calendar
from pathlib import Path
from .qt_compat import QTimer,QUrl
from .qt_compat import QImage,QDesktopServices
from .qt_compat import QLabel,QCheckBox,QComboBox,QPushButton,QHBoxLayout
from .ui_localization import InterfaceComboBox as QComboBox
from .filter_controls import FilterControls
from .display_style import action_style
from .processing_text import text


def input_signature(data,project):
    from ...core.studio_adapters.runtime_paths import accepted_selection_path
    accepted=accepted_selection_path(project,(data.get('atl') or {}).get('source_kind'))
    keys=("area","epsg","year","reviewed","points_approved","sensor","point_date_filter","filter_on","threshold","icesat_start","icesat_end")
    payload={key:data.get(key) for key in keys}
    if (data.get('atl') or {}).get('source_kind')=='insitu':
        for key in ('icesat_start','icesat_end','threshold','filter_on','point_date_filter'):payload.pop(key,None)
    payload["point_quality_policy"]="v8-huber-variance-3sigma-100trials-v1" if data.get("point_data_filter",True) else "no-huber-point-filter-v1"
    from ...core.ml.scientific_protocol import PROTOCOL_ID
    payload["scientific_protocol"]=PROTOCOL_ID
    payload["ensemble_policy"]="paper-14models-3ensembles-no-svr-no-uq-v2"
    payload["atl"]={key:(data.get("atl") or {}).get(key) for key in ("path","count","query_signature")}
    payload["composites"]=[{key:record.get(key) for key in ("path","sha256","month","use","settings","spectral")} for record in data.get("composites",[])]
    payload["osw"]=data.get("osw")
    if data.get("use_water"):payload["water"]=data.get("water")
    payload["accepted_selection_sha256"]=hashlib.sha256(accepted.read_bytes()).hexdigest() if accepted.is_file() else None
    return hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()


class ProcessingMixin:
    def _processing_code(self):
        from .studio_widget import LANGUAGES
        return LANGUAGES[self.language.currentText()]

    def _pt(self,key,**values):return text('en',key,**values)

    def build_processing_page(self):
        p=self.page("");self.processing_intro=p.itemAt(0).widget()
        self.processing_osw=QCheckBox();p.addWidget(self.processing_osw);self.processing_osw.hide()
        self.filter_controls=FilterControls();p.addWidget(self.filter_controls)
        self.filter_controls.slope.valueChanged.connect(self.filter_settings_changed);self.filter_controls.size.currentIndexChanged.connect(self.filter_settings_changed)
        self.processing_run=self.button(p,"",self.start_processing);action_style(self.processing_run)
        self.processing_phase=QLabel();self.processing_phase.setWordWrap(True);p.addWidget(self.processing_phase)
        self.processing_adjust=self.button(p,"Adjust map",self.adjust_map);self._adjust_dialog=None
        self.processing_result_title=QLabel();p.addWidget(self.processing_result_title)
        self.processing_maps=QComboBox();p.addWidget(self.processing_maps)
        self.processing_preview=self.button(p,"",self.preview_processing)
        self.processing_folder=self.button(p,"",self.open_processing_folder)
        self.processing_quality=self.button(p,"Quality plots",self.review_quality)
        self.processing_reference=QLabel();self.processing_reference.setWordWrap(True);p.addWidget(self.processing_reference)
        self.processing_legend=QLabel();self.processing_legend.setWordWrap(True)
        self.processing_swatch=QLabel();self.processing_swatch.setFixedHeight(12)
        self.processing_swatch.setStyleSheet("background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #08306b,stop:.45 #2171b5,stop:.75 #7fcdbb,stop:1 #ffffcc)")
        p.addWidget(self.processing_swatch);self.processing_swatch.hide()
        self.processing_legend.setStyleSheet("background:white;color:#20344c;padding:5px")
        p.addWidget(self.processing_legend);self.processing_legend.hide();p.addStretch()
        self.processing_result=None;self._processing_signature=None;self._processing_preview_meta=None;self._processing_overlay_image=None
        self.processing_translate();self.processing_update()

    def build_point_filter(self,p):
        row=QHBoxLayout();self.point_filter_title=QLabel('B2/B3 point data');row.addWidget(self.point_filter_title);row.addStretch()
        self.point_data_filter=QPushButton();self.point_data_filter.setObjectName('point-data-filter');self.point_data_filter.setCheckable(True);self.point_data_filter.setChecked(True);self.point_data_filter.setFixedWidth(90)
        self.point_data_filter.setStyleSheet('QPushButton:checked {background:#d7eee5;color:#14533c;border:1px solid #8ec5af}')
        row.addWidget(self.point_data_filter);p.addLayout(row);self.point_data_filter.toggled.connect(self.point_filter_changed)

    def point_filter_copy(self):
        copy={
            'en':('B2/B3 point data','Filter: On','Filter: Off'),
            'ar':('نقط B2/B3','فلتر: يعمل','فلتر: مغلق'),
            'fr':('Points B2/B3','Filtre : On','Filtre : Off'),
            'sw':('Pointi B2/B3','Kichujio: On','Kichujio: Off'),
            'ja':('B2/B3 点データ','フィルタ: 入','フィルタ: 切'),
            'zh':('B2/B3 点数据','筛选：开','筛选：关'),
            'it':('Punti B2/B3','Filtro: On','Filtro: Off'),
            'el':('Σημεία B2/B3','Φίλτρο: On','Φίλτρο: Off')}.get('en',('B2/B3 point data','Filter: On','Filter: Off'))
        self.point_filter_title.setText(copy[0]);self.point_data_filter.setText(copy[1] if self.point_data_filter.isChecked() else copy[2])
        self.point_data_filter.setAccessibleName('B2/B3 point data filter')
        self.point_data_filter.setToolTip('Huber Variance Fit · B2/B3 · 3σ. On: screen training points separately for each monthly composite. Off: skip this screening; valid features and processing boundaries are still required. Changing this setting requires new training. Source points and weights are preserved.')
    def point_filter_changed(self,*args):
        self.point_filter_copy()
        if not hasattr(self,'processing_result'):return
        self.save_project(silent=True);self.processing_update();self.analysis_guard();self.refresh_continue()

    def processing_translate(self):
        if not hasattr(self,"processing_run"):return
        for widget,key in [(self.processing_intro,"intro"),(self.processing_osw,"osw"),
            (self.processing_run,"run"),(self.processing_result_title,"outputs"),
            (self.processing_preview,"preview"),(self.processing_folder,"folder"),
            (self.processing_reference,"height")]:widget.setText(self._pt(key).replace('ICESat-2','In-situ') if self.is_insitu() else self._pt(key))
        self.point_filter_copy()
        if self.processing_maps.count() and self.processing_maps.itemData(0):
            self.processing_maps.setItemText(0,self._pt("combined"))
        if self._processing_preview_meta:self.processing_legend.setText(self._pt("limits",**self._processing_preview_meta))

    def processing_update(self):
        if not hasattr(self,"processing_run"):return
        self._processing_runtime_available=True
        self.processing_run.setEnabled(self._processing_runtime_available and not self.job)
        self.processing_phase.setText(self._pt("runtime") if True else self._pt("unavailable"))
        self.processing_run.setText(self._pt("run"))
        self.processing_maps.clear();valid=False
        if self.processing_result and "5" not in getattr(self,"_reset_stale",{}):
            try:
                data=json.loads((self.project/"project.json").read_text(encoding="utf-8"))
                if input_signature(data,self.project)!=self.processing_result["input_signature"]:raise ValueError("Inputs changed")
                if self.processing_result.get('used_osw',False)!=self.osw_enabled.isChecked() or self.processing_result.get('used_water',False)!=self.water_enabled.isChecked():raise ValueError('Processing domain selection changed')
                run,record=self._processing_record(self.processing_result["run"])
                from .map_artifacts import outputs
                for artifact in outputs(record):
                    self.processing_maps.addItem(artifact['label'],artifact['path']);self.processing_maps.setItemData(self.processing_maps.count()-1,artifact['purpose'],3)
                valid=True
            except (OSError,ValueError,KeyError):pass
        self.processing_adjust.setEnabled(valid and not self.job);self.filter_controls.setVisible(True)
        self.processing_preview.setEnabled(valid);self.processing_folder.setEnabled(valid)
        if not valid:
            self.processing_legend.hide();self.processing_swatch.hide();self._processing_preview_meta=None
            if self.map.overlay and self.map.overlay[0] is self._processing_overlay_image:
                self.map.clear_overlay()
            self._processing_overlay_image=None
        if valid:
            self.processing_phase.setText(self._pt('complete'))
            if {k:record.get('filtering',{}).get(k,v) for k,v in {'median_size':3,'slope_limit':35}.items()}!=self.filter_controls.settings():self.processing_run.setText('Apply filters · reuse raw SDB')
    def filter_settings_changed(self,*args):
        if hasattr(self,'processing_result'):self.processing_update()
    def _processing_record(self,run):
        from ...core.studio_adapters.runtime_paths import is_stage3_path
        run=Path(run).resolve()
        if not is_stage3_path(self.project,run):raise ValueError("Result outside project")
        record=json.loads((run/"status.json").read_text(encoding="utf-8"))
        if record.get("status")!="complete":raise ValueError("Processing result is incomplete")
        paths=[record["combined_raster"]]+[entry["filtered_raster"] for entry in record["outputs"]]
        if any(not is_stage3_path(self.project,path) or not Path(path).is_file() for path in paths):
            raise ValueError("Processing raster missing/outside run")
        return run,record

    def start_processing(self):
        if self.job:return
        reason=self.gate(5)
        if reason:self.info(reason);return
        from ...core.studio_adapters.engine import workflow
        from ...core.studio_adapters.sensors import sensor_schema
        schema=sensor_schema(self.sensor.currentText())
        records=[r for r in self.composites if r.get("use",True)]
        if not records or any(set((r.get("spectral") or {}).get("bands",{}))!=set(schema.bands) for r in records):
            self.info(self._pt("bands"));return
        use_osw=self.osw_enabled.isChecked();use_water=self.water_enabled.isChecked();filtering=self.filter_controls.settings()
        if use_osw and not (self.osw_state or {}).get("accepted"):
            self.info(self._pt("pending"));return
        self.clear_scene_preview();self.clear_osw_preview();self.save_project(silent=True)
        data=json.loads((self.project/"project.json").read_text(encoding="utf-8"))
        signature=input_signature(data,self.project);project=self.project;code='en'
        reuse=None
        if '5' not in self._reset_stale and self.processing_result and self.processing_result['input_signature']==signature and self.processing_result.get('used_osw',False)==use_osw and self.processing_result.get('used_water',False)==use_water:
            try:
                _,previous=self._processing_record(self.processing_result['run'])
                if previous.get('filtering',{'median_size':3,'slope_limit':35})!=filtering:reuse=self.processing_result['run']
            except (OSError,ValueError,KeyError):pass
        from .studio_widget import ROOT
        from ...core.studio_adapters.scientific_process import run_processing_isolated as run_processing
        def work(log,cancel):
            month_label=[''];last_model=['']
            def event(e):
                phase=e.get('phase');percent=e.get('percent')
                if phase=='worker_started':self._last_request_folder=e['request_folder'];return
                image=e.get('image_id','')
                if image and image!='combined':
                    stamp=image.split(':')[0]
                    try:month_label[0]=calendar.month_name[int(stamp[5:7])]+' '+stamp[:4]
                    except (ValueError,IndexError):month_label[0]=stamp
                if phase=='phase_timing':
                    from ...core.studio_adapters.timing import duration_text
                    log('Finished process · '+month_label[0]+' · '+e['stage'].replace('_',' ')+' · '+duration_text(e['duration_seconds']));return
                headline=False
                if phase=='image_started':label=f"Month {month_label[0]} · {e['image_number']} / {e['image_count']}";headline=True
                elif phase in ('matrix_sampling','feature_stack'):label=f"{month_label[0]} · Preparing {'log/ratio raster' if phase=='feature_stack' else 'sample matrix'}";percent=100*e.get('blocks',e.get('done_blocks',0))/max(1,e['total_blocks'])
                elif phase=='hyperparameter_fit':
                    label=f"{month_label[0]} · Tuning {e['model']} · setting {e['trial']}/{e['trial_count']} · fold {e['fold']}/{e['fold_count']}"
                    if last_model[0]!=e['model']:last_model[0]=e['model'];log(month_label[0]+' · Parameter search · '+e['model'])
                elif phase=='fit':label=f"{month_label[0]} · Training {e['model']} · {e.get('done_units',0)+1}/{e.get('total_units',17)}";headline=True
                elif phase=='ensemble_fit':label=f"{month_label[0]} · {e['model']} · "+', '.join(e['members']);headline=True
                elif phase=='model_evaluation':
                    if e.get('selected'):log('Winner · '+text(code,'evaluation',**{k:e[k] for k in ('model','R2','RMSE','score','wins')}))
                    return
                elif phase=='candidate_failed':label=e['model']+' · failed: '+e['message'];headline=True
                elif phase=='image_completed':label=month_label[0]+' · Complete · winner '+e['winner'];headline=True
                elif phase=='checkpoint_reused':label=month_label[0]+' · Reused completed '+str(e.get('message','checkpoint'));headline=True
                elif phase=='point_quality_skipped':label=month_label[0]+' · B2/B3 point filter Off · valid samples retained';headline=True
                elif phase=='mlp_epoch':label=month_label[0]+f" · MLP training · epoch {e['epoch']}/{e['max_epochs']}"
                else:
                    names={'input_validation':'Validating saved inputs','feature_stack':'Preparing log/ratio feature raster','spatial_split':'Five spatial clusters · four development and one internal selection','feature_selection':'Selecting log/ratio features (Automatic RANSAC)','search_progress':'Parameter search','base_progress':'Base-model comparison','ensemble_progress':'Ensemble comparison','scoring':'Five-metric score · 20 weight rounds · selecting winner','refit':'Final winner training','model_save':'Saving trained model','map_prediction':'Producing SDB map','median_filter':'Spatial median filter','slope_filter':'Slope filter','temporal_median':'Combining monthly SDB maps','point_quality_started':'Cleaning training points','point_quality_completed':'Training points ready','point_quality':'Huber Variance Fit','runtime_ready':'CPU runtime ready'}
                    label=month_label[0]+' · '+names.get(phase,phase.replace('_',' '))
                    if e.get('retained') is not None:label+=f" · retained {e['retained']},rejected {e['rejected']}";headline=True
                if percent is not None:label+=f" · {percent:.1f}%"
                log.progress({'stage3':True,'percent':percent,'label':label})
                if headline:log(label)
            return run_processing(project,ROOT,log,cancel,{'use_osw':use_osw,'use_water':use_water,**filtering,'refilter_from':reuse,'event':event,'controller':self._exec_controller,'cancel_message':text(code,'cancel')})
        def ready(result):
            if result.get("cancelled"):
                self.processing_phase.setText(self._pt("cancelled"));self.log(self._pt("cancelled"));return
            if result.get("paused"):
                self.processing_phase.setText("Paused");return
            try:self._processing_record(result["run"])
            except (OSError,ValueError,KeyError) as exc:
                self.operation_failed(str(exc));return
            self.clear_reset_stale(5)
            self.processing_result={"run":result["run"],"input_signature":signature,"used_osw":use_osw,"used_water":use_water}
            self.processing_update();self.log(self._pt("complete"))
            QTimer.singleShot(200,self.preview_processing)
        self.run_job(work,ready,operation="sdb_processing")

    def adjust_map(self):
        if self.job or not self.processing_result:return
        from .adjust_map import AdjustMapDialog
        if self._adjust_dialog and self._adjust_dialog.isVisible():self._adjust_dialog.raise_();return
        self._adjust_dialog=AdjustMapDialog(self);self._adjust_dialog.show()

    def resume_adjust_map(self,request):
        if self.job:return
        if self.processing_result!=request['baseline']:self.info('Current processing result changed. Open Adjust map again.');return
        self.adjust_map();dialog=self._adjust_dialog
        if not dialog:return
        settings=request['settings'];dialog.controls.restore(settings);dialog.slope_on.setChecked(settings['slope_enabled']);dialog.fill.setChecked(settings['fill_gaps']);dialog.gap.setValue(settings['max_gap']);dialog.radius.setValue(settings['fill_radius']);dialog.generate()

    def preview_processing(self):
        if self.job or not self.processing_result or not self.area:return
        path=self.processing_maps.currentData()
        if not path:return
        self.render_processing_path(path,self.processing_result["run"])

    def render_processing_path(self,path,run,temporary=False):
        if self.job or not self.area:return
        self._processing_record(run)
        from ...core.studio_adapters.runtime_paths import is_stage3_path
        run_root=Path(run).resolve()
        if not is_stage3_path(self.project,path):raise ValueError('Preview outside processing project')
        self.clear_scene_preview();area=self.area
        from ...core.studio_adapters.preview_process import render_depth
        def ready(result):
            if result.get("cancelled"):return
            image=QImage(result["rgba"],result["width"],result["height"],result["width"]*4,QImage.Format_RGBA8888).copy()
            is_mask=result["tags"].get("display_kind")=="interpolated_pixels"
            caption='Interpolated pixels · IDW estimates' if is_mask else self._pt('height')
            legend={'description':caption,'color':'#cd44d2'} if is_mask else {'description':caption,'minimum':result['minimum'],'maximum':result['maximum'],'color':'qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #08306b,stop:1 #ffffcc)'}
            previous=self.map.active_raster
            self.map.set_overlay(image,result['bounds'],Path(path).name+' · '+caption,layer_id=('adjust-preview:' if temporary else 'sdb:')+str(path),legend=legend);self._processing_overlay_image=image
            self.map.layers[self.map.active_raster].update(source_path=str(path),artifact_name=Path(path).name);self.profile_display_layer(self.map.active_raster)
            if is_mask and previous in self.map.layers:self.map.set_layer_visibility(previous,True)
            if self.map.roi:self.map.fit(self.map.roi)
            self._processing_preview_meta=None if is_mask else {key:result[key] for key in ('minimum','maximum')}
            self.processing_legend.setText(caption if is_mask else self._pt('limits',**self._processing_preview_meta));self.processing_legend.show();self.processing_swatch.setVisible(not is_mask)
            self.map_status.setText(caption if is_mask else caption+' · '+self._pt('limits',**self._processing_preview_meta))
            self.map.setToolTip('')
        def render(log,cancel):
            try:return render_depth(path,area,cancelled=cancel)
            except InterruptedError:return {"cancelled":True}
        self.run_job(render,ready,operation="sdb_preview")

    def open_processing_folder(self):
        if self.processing_result and "5" not in getattr(self,"_reset_stale",{}):
            run,_=self._processing_record(self.processing_result["run"])
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(run)))
