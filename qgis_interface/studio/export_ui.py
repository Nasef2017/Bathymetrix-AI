from ...core.studio_adapters.runtime_paths import export_allowed,workspace
"""One progressive export action, independent of Validation calculation."""
import json,uuid,datetime as dt
from pathlib import Path
from .qt_compat import QPushButton,QFileDialog
from .display_style import action_style
EXPORT_LABELS={'en':'Export results','ar':'تصدير النتائج','fr':'Exporter les résultats','sw':'Hamisha matokeo','ja':'結果をエクスポート','zh':'导出结果','it':'Esporta risultati','el':'Εξαγωγή αποτελεσμάτων'}

class ExportMixin:
    def build_export_controls(self,bar):
        self.export_results_button=QPushButton('Export results');self.export_results_button.setObjectName('export-results');self.export_results_button.clicked.connect(self.export_analysis);bar.addWidget(self.export_results_button)
        # Compatibility name for the same global action; no duplicate page button.
        self.validation_export=self.export_results_button
    def refresh_export(self):
        if not hasattr(self,'export_results_button'):return
        from .studio_widget import LANGUAGES
        self.export_results_button.setText(EXPORT_LABELS[LANGUAGES[self.language.currentText()]])
        available=bool(self.area) and self.job is None and self.preview_job is None and not getattr(self,'_reset_fault',False)
        self.export_results_button.setEnabled(available);self.export_results_button.setToolTip('Save completed results through step '+str(self.index+1)+'. Validation points are optional.')
    def advance_or_export(self,checked=False):
        if self.index==7:self.export_analysis()
        else:self.go(min(7,self.index+1))
    def _collect_export_context(self,step):
        project=self.project;notes=[];record=None;folder=None;quality=None
        if step==8 and self.analysis_result:
            try:
                record=self.checked_analysis(self.analysis_result);folder=self.analysis_result['run']
            except (ValueError,OSError,KeyError) as error:notes.append('Validation/report not included: '+str(error))
        if step>=4 and self.quality_result:
            try:quality=self.checked_analysis(self.quality_result)
            except (ValueError,OSError,KeyError) as error:notes.append('Quality charts not included: '+str(error))
        self.save_project(silent=True);data=json.loads((project/'project.json').read_text(encoding='utf-8'))
        review_rows=[row[0] for row in self.accepted()] if step>=4 and self.atl else None
        points=self.point_rows() if step>=4 and self.atl else []
        analysis_info=None
        if step==8 and self.analysis_result and not self.analysis_result.get('stale') and self.analysis_result.get('input_fingerprint')==self.analysis_fingerprint():
            import hashlib
            form_hash=hashlib.sha256(json.dumps(self.validation_form.state(),sort_keys=True).encode()).hexdigest()
            if self.analysis_result.get('form_signature') in (None,form_hash):analysis_info=dict(self.analysis_result)
        return project,notes,record,folder,quality,data,review_rows,points,analysis_info

    def _prepare_export_plots(self,project,data,step,notes,record,folder,quality,points,analysis_info,log,cancel):
        from ...core.studio_adapters.export_scope import snapshot
        scoped=snapshot(project,data,step,notes);fresh_record=record;fresh_folder=folder;fresh_quality=quality
        if step>=4 and (data.get('atl') or {}).get('path'):
            from .processing_task import run_processing
            from ...core.studio_adapters.progress import SliceLog
            from .studio_widget import ROOT
            plot_log=SliceLog(log,0,55)
            result=run_processing(project,ROOT,plot_log,cancel,dict(analysis_mode='export_diagnostics',payload=dict(step=step,points=points,include_processing=bool(scoped.get('processing_result')),include_correction=bool(((scoped.get('correction') or {}).get('result') or {}).get('accepted')),analysis_info=analysis_info),event=lambda e:plot_log.progress(e),controller=self._exec_controller,cancel_message='Cancelling plot preparation;source data preserved.'))
            if result.get('cancelled') or result.get('paused'):raise InterruptedError('Export cancelled')
            plot_folder=Path(result['run']);plots=json.loads((plot_folder/'status.json').read_text(encoding='utf-8'));fresh_quality=plots;notes.extend(plots.get('notes',[]))
            if plots.get('presentation',{}).get('paper')=='A4':
                fresh_record=plots;fresh_folder=plot_folder;notes[:]=[v for v in notes if not v.startswith('Validation/report not included:')];notes.append('Saved comparison graphics regenerated from verified results;metrics unchanged.')
            notes[:]=[v for v in notes if not v.startswith('Quality charts not included:')]
            copy_log=SliceLog(log,55,100)
        else:copy_log=log
        return fresh_folder,fresh_record,fresh_quality,copy_log

    def export_analysis(self):
        if self.job or self.preview_job:return
        if not self.area:self.info('Select a study area before finalizing results.');return
        try:
            step=self.index+1
            project,notes,record,folder,quality,data,review_rows,points,analysis_info=self._collect_export_context(step)
            from ...core.studio_adapters.results_export import finalize_project_results
            from .qt_compat import QDesktopServices,QUrl
            def ready(path):
                self.last_export_path=path;self.log('Finalized project results in: '+str(path))
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
            def work(log,cancel):
                fresh_folder,fresh_record,fresh_quality,copy_log=self._prepare_export_plots(project,data,step,notes,record,folder,quality,points,analysis_info,log,cancel)
                return finalize_project_results(project,fresh_folder,fresh_record,copy_log,cancel,through_step=step,data=data,notes=notes,quality=fresh_quality,review_rows=review_rows)
            self.run_job(work,ready,operation='export_results')
        except (ValueError,OSError) as error:self.info(str(error))

    def export_portable_copy(self):
        if self.job or self.preview_job:return
        if not self.area:self.info('Select a study area before exporting results.');return
        public_root=self.project/'outputs';destination=QFileDialog.getExistingDirectory(self,'Export portable copy',str(public_root if public_root.is_dir() else self.project))
        if not destination:return
        try:
            if not export_allowed(destination):raise ValueError('Choose an export folder')
            step=self.index+1
            project,notes,record,folder,quality,data,review_rows,points,analysis_info=self._collect_export_context(step)
            target=Path(destination)/('Bathymetrix_AI_'+self.year.currentText()+'_Step'+str(step).zfill(2)+'_Results_'+dt.datetime.now().strftime('%Y%m%d-%H%M%S')+'_'+uuid.uuid4().hex[:6])
            from ...core.studio_adapters.results_export import export_results
            def ready(path):self.last_export_path=path;self.info('Exported portable copy: '+path)
            def work(log,cancel):
                fresh_folder,fresh_record,fresh_quality,copy_log=self._prepare_export_plots(project,data,step,notes,record,folder,quality,points,analysis_info,log,cancel)
                return export_results(project,fresh_folder,target,fresh_record,copy_log,cancel,through_step=step,data=data,notes=notes,quality=fresh_quality,review_rows=review_rows)
            self.run_job(work,ready,operation='export_results')
        except (ValueError,OSError) as error:self.info(str(error))
