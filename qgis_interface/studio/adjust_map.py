"""Explicit post-training preview/apply dialog;original project result is retained."""
import json
from pathlib import Path
from .qt_compat import QTimer
from .qt_compat import QTextOption
from .qt_compat import QDialog,QVBoxLayout,QHBoxLayout,QCheckBox,QSpinBox,QLabel,QPushButton,QComboBox,QPlainTextEdit
from .ui_localization import InterfaceComboBox as QComboBox
from .filter_controls import FilterControls
from .display_style import action_style


class AdjustMapDialog(QDialog):
    def __init__(self,owner):
        super().__init__(owner);self.owner=owner;self.project=owner.project;self.baseline=dict(owner.processing_result);self.candidate=None;self._applied=False
        _,self.original=owner._processing_record(self.baseline['run']);self.initial=self.original.get('filtering',{})
        self.setWindowTitle('Adjust map · saved predictions');self.resize(530,700);layout=QVBoxLayout(self)
        help=QLabel('Preview changes to monthly maps, then combine them again. Models and source imagery are reused. Your current result stays unchanged until Apply.');help.setWordWrap(True);layout.addWidget(help)
        self.controls=FilterControls();layout.addWidget(self.controls)
        self.slope_on=QCheckBox('Apply slope limit');layout.addWidget(self.slope_on)
        self.fill=QCheckBox('Fill enclosed slope gaps · IDW');layout.addWidget(self.fill)
        row=QHBoxLayout();layout.addLayout(row);row.addWidget(QLabel('Maximum gap · pixels'));self.gap=QSpinBox();self.gap.setRange(1,100);row.addWidget(self.gap)
        row=QHBoxLayout();layout.addLayout(row);row.addWidget(QLabel('Search radius · pixels'));self.radius=QSpinBox();self.radius.setRange(1,30);row.addWidget(self.radius)
        note=QLabel('Original NoData and polygon boundaries stay unchanged. Only small enclosed gaps created by slope rejection can be filled. Estimates are marked separately;remaining steep pixels are reported.');note.setWordWrap(True);layout.addWidget(note)
        self.status=QLabel();self.status.setWordWrap(True);layout.addWidget(self.status)
        self.baseline_title=QLabel(owner.review_label('current'));layout.addWidget(self.baseline_title)
        self.current_maps=QComboBox();layout.addWidget(self.current_maps)
        self.current_maps.currentIndexChanged.connect(self.show_current_map)
        self.preview_title=QLabel(owner.review_label('candidate'));layout.addWidget(self.preview_title)
        self.maps=QComboBox();layout.addWidget(self.maps);self.maps.currentIndexChanged.connect(self.show_map)
        self.file_info=QPlainTextEdit();self.file_info.setReadOnly(True);self.file_info.setMaximumHeight(86);self.file_info.setWordWrapMode(QTextOption.WrapAnywhere);layout.addWidget(self.file_info)
        row=QHBoxLayout();layout.addLayout(row)
        self.preview=QPushButton('Preview');self.apply=QPushButton('Apply');self.reset=QPushButton('Reset');self.close_button=QPushButton('Close')
        for b in (self.preview,self.apply,self.reset,self.close_button):row.addWidget(b)
        action_style(self.preview);action_style(self.apply)
        self.preview.clicked.connect(self.generate);self.apply.clicked.connect(self.commit);self.reset.clicked.connect(lambda:self.restore());self.close_button.clicked.connect(self.reject)
        for signal in (self.controls.slope.valueChanged,self.controls.size.currentIndexChanged,self.slope_on.toggled,self.fill.toggled,self.gap.valueChanged,self.radius.valueChanged):signal.connect(self.changed)
        self.timer=QTimer(self);self.timer.timeout.connect(self.update_busy);self.timer.start(150);self.restore(False)

    def clear_previews(self):
        for key in list(self.owner.map.layers):
            if key.startswith('adjust-preview:'):self.owner.map.remove_layer(key)

    def settings(self):
        values=self.controls.settings()
        values.update(slope_enabled=self.slope_on.isChecked(),fill_gaps=self.fill.isChecked() and self.slope_on.isChecked(),max_gap=self.gap.value(),fill_radius=self.radius.value())
        return values

    def current(self):
        from .processing_ui import input_signature
        if self.owner.project!=self.project:raise ValueError('Project changed;reopen Adjust map')
        data=json.loads((self.project/'project.json').read_text(encoding='utf-8'))
        if input_signature(data,self.project)!=self.baseline['input_signature']:raise ValueError('Inputs changed;reopen Adjust map')
        if self.owner.osw_enabled.isChecked()!=self.baseline.get('used_osw',False) or self.owner.water_enabled.isChecked()!=self.baseline.get('used_water',False):raise ValueError('Processing masks changed')

    def restore(self,restore_map=True):
        if self.owner.job:return
        self.controls.restore(self.initial);self.slope_on.setChecked(self.initial.get('slope_enabled',True));self.fill.setChecked(self.initial.get('fill_gaps',False));self.gap.setValue(self.initial.get('max_gap',9));self.radius.setValue(self.initial.get('fill_radius',3))
        self.candidate=None;self.maps.clear();self.status.setText('Choose settings,then Preview. No training will run.');self.changed()
        self.clear_previews()
        from .map_artifacts import outputs
        self.current_maps.blockSignals(True);self.current_maps.clear()
        for artifact in outputs(self.original):self.current_maps.addItem(artifact['label'],artifact)
        self.current_maps.blockSignals(False)
        if restore_map:QTimer.singleShot(0,self.owner.preview_processing)

    def changed(self,*args):
        self.controls.slope.setEnabled(self.slope_on.isChecked());self.controls.sketch.setEnabled(self.slope_on.isChecked());self.fill.setEnabled(self.slope_on.isChecked())
        self.gap.setEnabled(self.fill.isChecked() and self.slope_on.isChecked());self.radius.setEnabled(self.gap.isEnabled())
        if self.candidate and self.settings()!=self.candidate['settings']:self.status.setText('Settings changed. Preview again before Apply.')
        self.update_busy()

    def update_busy(self):
        busy=self.owner.job is not None
        for b in (self.preview,self.reset,self.close_button):b.setEnabled(not busy)
        self.maps.setEnabled(not busy and self.maps.count()>0);self.current_maps.setEnabled(not busy)
        self.apply.setEnabled(not busy and bool(self.candidate) and self.candidate['settings']==self.settings())
        for w in (self.controls,self.slope_on,self.fill,self.gap,self.radius):w.setEnabled(not busy)
        if not busy:
            self.controls.slope.setEnabled(self.slope_on.isChecked());self.fill.setEnabled(self.slope_on.isChecked());self.gap.setEnabled(self.fill.isChecked() and self.slope_on.isChecked());self.radius.setEnabled(self.gap.isEnabled())

    def generate(self):
        if self.owner.job:return
        try:self.current()
        except (OSError,ValueError,KeyError) as error:self.owner.info(str(error));return
        from .studio_widget import ROOT
        from ...core.studio_adapters.scientific_process import run_processing_isolated as run_processing
        self.clear_previews()
        settings=self.settings();self.status.setText('Working · reusing saved raw maps. No model training.');self.candidate=None
        def event(e):
            phase=e.get('phase','');image=e.get('image_id','').split(':')[0];done=e.get('done_blocks');total=e.get('total_blocks')
            if phase=='worker_started':return
            if phase=='phase_timing':
                from ...core.studio_adapters.timing import duration_text
                log(image+' · Finished '+e['stage'].replace('_',' ')+' · '+duration_text(e['duration_seconds']));return
            percent=100*done/max(1,total) if done is not None and total is not None else e.get('percent')
            label=image+' · '+{'median_filter':'Spatial median','slope_filter':'Slope filter' if settings['slope_enabled'] else 'Slope bypass','gap_fill':'Filling enclosed slope gaps','slope_recheck':'Checking adjusted slopes','temporal_median':'Combining adjusted months'}.get(phase,phase.replace('_',' '))
            log.progress(dict(stage3=True,percent=percent,label=label))
            if phase in ('image_started','checkpoint_reused'):log(label+' · saved raw predictions;no training')
            if phase=='gap_summary':
                detail=e.get('interpolation') or {};audit=e.get('slope_recheck') or {}
                log(image+f" · IDW filled {detail.get('interpolated_pixels',0)} pixels · remaining above slope limit: {audit.get('remaining_above_limit','not rechecked')}")
        log=None
        def work(job_log,cancel):
            nonlocal log
            log=job_log
            return run_processing(self.project,ROOT,job_log,cancel,dict(use_osw=self.baseline.get('used_osw',False),use_water=self.baseline.get('used_water',False),**settings,refilter_from=self.baseline['run'],event=event,controller=self.owner._exec_controller,cancel_message='Cancelling map adjustment;current accepted result is retained.'))
        def ready(result):
            if result.get('cancelled') or result.get('paused'):self.status.setText('Preview stopped. Current result retained.');return
            try:
                self.current();_,record=self.owner._processing_record(result['run'])
                details=[json.loads((Path(row['filtered_raster']).parent/'lineage.json').read_text(encoding='utf-8')) for row in record['outputs']]
                self.candidate=dict(run=result['run'],settings=settings);self.maps.blockSignals(True);self.maps.clear();self.maps.addItem('Choose a preview output',None)
                from .map_artifacts import outputs
                self.preview_artifacts=outputs(record)
                for artifact in self.preview_artifacts:self.maps.addItem(artifact['label'],artifact['path'])
                self.maps.setCurrentIndex(1)
                self.maps.blockSignals(False)
                filled=sum((d.get('interpolation') or {}).get('interpolated_pixels',0) for d in details);remaining=sum((d.get('slope_recheck') or {}).get('remaining_above_limit',0) for d in details)
                self.status.setText(f'Preview ready · {filled:,} monthly pixels interpolated'+(f' · {remaining:,} remain above slope limit after interpolation.' if settings['fill_gaps'] else '.')+' Current result is unchanged until Apply.')
                QTimer.singleShot(200,self.show_map)
            except (OSError,ValueError,KeyError) as error:self.owner.info(str(error))
        self.owner._active_adjustment_request=dict(baseline=self.baseline,settings=settings)
        self.owner.run_job(work,ready,operation='adjust_map',on_error=lambda message:self.status.setText('Preview failed. Current result retained.'))
        self.update_busy()

    def show_map(self,*args):
        if self.owner.job or not self.candidate or not self.maps.currentData():return
        artifact=next(v for v in self.preview_artifacts if v['path']==self.maps.currentData());self.file_info.setPlainText('NEW PREVIEW · '+artifact['purpose']+'\n'+str(artifact['path']))
        self.owner.render_processing_path(self.maps.currentData(),self.candidate['run'],temporary=True)

    def show_current_map(self,*args):
        if self.owner.job:return
        artifact=self.current_maps.currentData()
        if artifact:
            self.file_info.setPlainText('CURRENT ACCEPTED · '+artifact['purpose']+'\n'+str(artifact['path']))
            self.owner.render_processing_path(artifact['path'],self.baseline['run'])

    def commit(self):
        if self.owner.job or not self.candidate or self.settings()!=self.candidate['settings']:return
        try:self.current();self.owner._processing_record(self.candidate['run'])
        except (OSError,ValueError,KeyError) as error:self.owner.info(str(error));return
        self.clear_previews()
        self.owner.processing_result={**self.baseline,'run':self.candidate['run'],'previous_run':self.baseline['run']}
        self.owner.filter_controls.restore(self.candidate['settings']);self.owner.processing_update();self.owner.save_project(silent=True);self.owner.log('Adjusted monthly maps and Global SDB applied. Original run retained: '+self.baseline['run'])
        self._applied=True;self.accept()

    def closeEvent(self,event):
        if self.owner.job:event.ignore();return
        super().closeEvent(event)

    def done(self,result):
        if self.owner.job:return
        self.clear_previews();self.timer.stop();super().done(result)
        QTimer.singleShot(0,self.owner.preview_processing)
