"""User-confirmed Reset for one owned step;dependent results remain on disk."""
import json
from pathlib import Path
from datetime import datetime,timezone
from .qt_compat import QSignalBlocker
from .qt_compat import QMessageBox
from ...core.studio_adapters import reset_store


class ResetMixin:
    def build_reset_controls(self,bar):
        from .qt_compat import QPushButton
        self._reset_stale={};self._reset_history=[];self._reset_in_progress=False;self._reset_fault=False
        self.reset_step_button=QPushButton('Reset step');self.reset_step_button.setToolTip('Clear only this step and its managed outputs;confirmation required.')
        self.reset_step_button.clicked.connect(self.reset_current_step);bar.addWidget(self.reset_step_button)

    def clear_reset_stale(self,step):
        if getattr(self,'_reset_in_progress',False):return
        getattr(self,'_reset_stale',{}).pop(str(step),None)
        if hasattr(self,'map'):
            for key,row in self.map.layers.items():
                if self.layer_step(key)==step:row.pop('stale_after_reset',None)
            self.map.layersChanged.emit()

    def apply_stale_layers(self):
        for key,row in list(self.map.layers.items()):
            if str(self.layer_step(key)) in self._reset_stale:
                row['stale_after_reset']=True;self.map.set_layer_visibility(key,False)

    def masks_reviewed_after_reset(self):
        if (not self.water_enabled.isChecked() or (self.water_state or {}).get('accepted')) and (not self.osw_enabled.isChecked() or (self.osw_state or {}).get('accepted')) and not getattr(self,'_domain_error',None):self.clear_reset_stale(4)

    def reset_gate(self,n):
        if getattr(self,'_reset_fault',False):return 'Reopen this project to recover an interrupted Reset.'
        for step in sorted(int(v) for v in getattr(self,'_reset_stale',{})):
            if step<n:return f'Review step {step+1} after Reset before continuing.'
        return None

    def reset_busy(self):
        return bool(self.job or self.preview_job or getattr(self,'_identify_job',None) or getattr(self,'_reset_in_progress',False))

    def reset_current_step(self):
        if self.reset_busy():self.info('Finish or pause the active task before Reset.');return
        self.save_project(silent=True)
        try:plan=reset_store.plan(self.project,self.index)
        except (OSError,ValueError) as error:self.info(str(error));return
        from .studio_widget import STEPS,LANGUAGES
        label=STEPS[LANGUAGES[self.language.currentText()]][self.index]
        box=QMessageBox(QMessageBox.Warning,'Reset step '+str(self.index+1),f'Reset {label}?\n\nDelete {plan["count"]:,} managed files ({plan["bytes"]/1048576:.1f} MiB) from this step only. Clear its results and approval. Parameter choices are retained.\n\nOther step files and external imported originals are retained. Dependent results become stale until reviewed or rerun. Step work counters restart;history is retained.',QMessageBox.Yes|QMessageBox.Cancel,self)
        box.setDefaultButton(QMessageBox.Cancel);box.button(QMessageBox.Yes).setText('Reset this step')
        box.setDetailedText('Project: '+str(self.project)+'\n\nManaged roots:\n'+'\n'.join(plan['roots'])+'\n\nFiles:\n'+'\n'.join(v['path'] for v in plan['files']))
        if box.exec()!=QMessageBox.Yes:return
        if self.reset_busy():self.info('A task started while reviewing Reset. Finish it and confirm again.');return
        self.execute_step_reset(plan)

    def execute_step_reset(self,plan):
        if self.reset_busy():raise ValueError('Reset blocked while a task is active')
        if Path(plan['project']).resolve()!=self.project.resolve() or plan['step']!=self.index:raise ValueError('Reset project/step changed;confirm again')
        self._reset_in_progress=True;transaction=None;journal=None;committed=False
        try:
            transaction,journal=reset_store.stage(plan)
            self.preview_timer.stop();self.osw_review_timer.stop();self.pending_preview=None;self.preview_generation+=1;self.map.cancel_drawing()
            if hasattr(self,'info_button'):self.info_button.setChecked(False)
            step=self.index
            self.clear_owned_step(step)
            self.invalidate_analysis_after_reset(step)
            if 'paused-operation.json' in plan['roots']:self._paused_info=None;self.update_pause_button()
            affected=reset_store.DEPENDENTS[step]
            if step==1 and self.ready_composite_mode:affected=()
            for dependent in affected:self._reset_stale[str(dependent)]=dict(source_step=step+1,reset_id=journal['id'])
            self._reset_stale.pop(str(step),None)
            self._reset_history.append(dict(id=journal['id'],step=step+1,at=journal['created_at'],files=plan['count']))
            # Shared ledger keeps history but excludes only this step's old work.
            from ...core.studio_adapters.timing import read_ledger,totals
            from ...core.studio_adapters.providers import json_atomic
            ledger=read_ledger(self.project)
            for row in ledger['operations']:
                if row['step']==str(step+1):row.setdefault('reset_ids',[]).append(journal['id'])
            ledger['totals']=totals(ledger);json_atomic(self.project/'process-timings.json',ledger)
            for key,row in list(self.map.layers.items()):
                if self.layer_step(key) in affected:row['stale_after_reset']=True;self.map.set_layer_visibility(key,False)
            self.save_project(silent=True);committed=True;reset_store.finish(transaction,journal)
            self.log(f'Reset step {step+1}: deleted {plan["count"]:,} managed files. Other step files retained;dependent results require review.')
        except (OSError,ValueError,KeyError) as error:
            if transaction and not committed:
                try:reset_store.rollback(transaction,journal)
                except Exception as recovery:self.log('Reset recovery required: '+str(recovery))
                self._reset_fault=True
            self.info('Reset could not finish: '+str(error)+(' Files are staged safely;cleanup will retry when reopening.' if committed else ' Reopen the project before continuing.'))
        finally:
            self._reset_in_progress=False;self.processing_update();self.refresh_continue();self.update_elapsed()

    def layer_step(self,key):
        if key=='study':return 0
        if key=='noaa':return 1
        if key.startswith(('median:','scene:','preview:','review:')):return 2
        if key=='points':return 3
        if key in ('water','osw','deep','domain'):return 4
        if key.startswith(('sdb:','adjust-preview:')):return 5
        if key=='controls' or key.startswith(('correction:','correction-preview:')):return 6
        return None

    def clear_owned_step(self,step):
        for key in list(self.map.layers):
            if self.layer_step(key)==step:self.map.remove_layer(key)
        if step==0:
            self.area=None;self.map.geometry=None;self.map.roi=[];self.map._call('resetArea');self.crs.setText('Processing CRS: not selected')
        elif step==1:
            self.noaa_result=None;self.update_noaa_grid();self.noaa_status.setText('NOAA ranking reset. Fetch the ranking again.')
            for check in self.month_checks:
                blocker=QSignalBlocker(check);check.setChecked(False);check.setEnabled(False);check.setStyleSheet('');del blocker
        elif step==2:
            self.items=[];self.files=[];self.composites=[];self.reviewed=False;self.ready_composite_mode=False;self.local_registered=False;self._pending_composite_import=None;self._mask_only_review=False
            self.preview_item=None;self.median_preview_result=None;self.median_preview_visible=False;self.median_toolbar.hide();blocker=QSignalBlocker(self.scene_panel);self.scene_panel.set_items([],self.selected_months());del blocker;self.update_water_methods()
        elif step==3:
            self._reference_sources={};self.insitu_form.restore(None);self.insitu_form.hide()
            self.atl=None;self.points_approved=False;self._atl_query_signature=None;self._date_filter_source=None;self._date_filter_range=None;self.map.set_points([]);self.update_ice_state();self.filter_points()
        elif step==4:
            self.water_state=None;self.osw_state=None;self.deep_reference=None;self._pending_osw=None;self._pending_mask_preview=None;self._domain_error=None;self.clear_osw_preview();self.map.set_water(None);self.map.set_osw(None);self.map.set_deep_reference(None);self.map.set_domain(None);self.update_osw_state();self.update_deep_controls();self.water_status.setText('No water polygon accepted.')
        elif step==5:
            self.processing_result=None;self._processing_signature=None;self.processing_maps.clear();self.processing_legend.hide();self.processing_swatch.hide()
        elif step==6:
            self._restoring_correction=True
            self.correction_source_spec=None;self.correction_review=None;self.correction_candidate=None;self.correction_result=None;self.map.set_controls([]);self.control_file.setText('No control-point file.');self.control_field.clear();self.control_x.clear();self.control_y.clear();self.control_crs.clear();self.control_reference.clear();self.control_same_reference.setChecked(False);self.control_convention.setCurrentIndex(0);self.correction_outputs.clear();self.correction_preview.setEnabled(False);self.correction_accept.setEnabled(False);self.control_pairs.setEnabled(False);self.control_status.setText('Control-point correction reset.');self.datum_shift_label.clear();self._restoring_correction=False
        for attr in ('_control_pairs_dialog','_median_review_dialog','_osw_review_dialog','_water_review_dialog','_adjust_dialog'):
            dialog=getattr(self,attr,None)
            if dialog and dialog.isVisible():dialog.reject()
