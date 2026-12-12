"""Durable user pause requests; resume only unchanged scientific inputs."""
import hashlib,json
from pathlib import Path
from ...core.studio_adapters.providers import json_atomic
from .display_style import action_style

def fingerprint(path):
    data=json.loads(Path(path).read_text(encoding='utf-8'))
    keys=('area','year','sensor','months','count','items','scene_review','composites','atl','threshold','icesat_start','icesat_end','download_threshold','water','osw','use_water','use_osw','pending_composite_import','correction_inputs')
    def clean(value):
        if isinstance(value,dict):return {k:clean(v) for k,v in value.items() if not k.startswith('_')}
        if isinstance(value,list):return [clean(v) for v in value]
        return value
    return hashlib.sha256(json.dumps(clean({key:data.get(key) for key in keys}),sort_keys=True).encode()).hexdigest()

class PauseMixin:
    def configure_pause(self,job,operation):
        methods={'rank_water':'rank_water','search':'search','download':'download','build_previews':'build_previews','complete_spectral':'complete_spectral','generate_water':'generate_water','start_osw':'resume_osw','icesat':'icesat','start_composite_import':'start_composite_import','sdb_processing':'start_processing','adjust_map':'resume_adjust_map','spatial_correction':'resume_correction','analysis':'resume_analysis'}
        action=methods.get(operation)
        job.is_bridge=operation in ('sdb_processing','adjust_map','spatial_correction','analysis');job.pause_supported=action is not None
        job.resume_spec={'action':action,'project':str(self.project),'fingerprint':fingerprint(self.project/'project.json')} if action else None
        if operation=='analysis' and action:job.resume_spec['analysis']=self._active_analysis
        if operation=='adjust_map' and action:job.resume_spec['adjustment']=self._active_adjustment_request
        job.signals.paused.connect(lambda:self.record_pause(job))
    def record_pause(self,job):
        if not job.resume_spec:return
        self._paused_info=job.resume_spec;json_atomic(self.project/'paused-operation.json',self._paused_info)
        self.log('Analysis paused safely. Resume recomputes this read-only analysis;original data are unchanged.' if job.resume_spec.get('analysis') else 'Paused safely. Completed checkpoints are saved. Resume is available after reopening this project.');self.update_pause_button()
    def update_pause_button(self):
        if not hasattr(self,'pause_button'):return
        from ...core.execution_control import ExecutionState
        job=self.job
        ctrl=getattr(self,'_exec_controller',None)
        cstate=ctrl.state if ctrl is not None else ExecutionState.IDLE
        if job is not None:
            if getattr(job,'is_bridge',False):
                if cstate==ExecutionState.PAUSED:
                    self.pause_button.setText('Resume');action_style(self.pause_button,'resume')
                    self.pause_button.setEnabled(True)
                elif cstate==ExecutionState.PAUSE_REQUESTED:
                    self.pause_button.setText('Pausing...');action_style(self.pause_button,'pausing')
                    self.pause_button.setEnabled(False)
                else:
                    self.pause_button.setText('Pause');action_style(self.pause_button,'pause')
                    self.pause_button.setEnabled(getattr(job,'pause_supported',False) and cstate in (ExecutionState.RUNNING,ExecutionState.RESUMING,ExecutionState.IDLE))
            else:
                pause_event=getattr(job,'pause_event',None);pausing=pause_event.is_set() if pause_event is not None else False
                self.pause_button.setText('Pausing...' if pausing else 'Pause');action_style(self.pause_button,'pausing' if pausing else 'pause')
                self.pause_button.setEnabled(getattr(job,'pause_supported',False) and not pausing)
        else:
            self.pause_button.setText('Resume' if self._paused_info else 'Pause');self.pause_button.setEnabled(bool(self._paused_info));action_style(self.pause_button,'resume' if self._paused_info else 'pause')
    def pause_or_resume(self):
        from ...core.execution_control import ExecutionState
        job=self.job
        ctrl=getattr(self,'_exec_controller',None)
        if job is not None:
            if not getattr(job,'pause_supported',False):return
            if getattr(job,'is_bridge',False) and ctrl is not None:
                if ctrl.state==ExecutionState.PAUSED:
                    ctrl.resume();self.log('Resuming execution from checkpoint...');self.update_pause_button();return
                if ctrl.state in (ExecutionState.RUNNING,ExecutionState.RESUMING):
                    ctrl.request_pause();self.log('Pause requested — waiting for the current operation to reach a safe checkpoint.');self.update_pause_button();return
                return
            if ctrl is not None:ctrl.request_pause()
            job.pause_event.set();self.log('Pause requested — waiting for the current operation to reach a safe checkpoint.');self.update_pause_button();return
        info=self._paused_info
        if not info:return
        self.save_project(silent=True)
        if fingerprint(self.project/'project.json')!=info['fingerprint']:
            self.info('Scientific inputs changed since Pause. Start a new operation;the old checkpoints remain archived.');return
        if info.get('analysis'):self._active_analysis=info['analysis']
        action=info['action'];self._paused_info=None
        path=self.project/'paused-operation.json'
        if path.exists():path.unlink()
        self._resuming=True
        try:
            if action=='preview_scene':
                item=next(i for i in self.items if i['id']==info['item']);self.preview_scene(item)
            elif action=='preview_median':
                record=next(i for i in self.composites if i['path']==info['item']);self.preview_median(record)
            elif action=='resume_adjust_map':self.resume_adjust_map(info['adjustment'])
            else:getattr(self,action)()
        finally:self._resuming=False;self.update_pause_button()
    def restore_pause(self):
        path=self.project/'paused-operation.json';self._paused_info=None
        if path.exists():
            try:self._paused_info=json.loads(path.read_text(encoding='utf-8'))
            except (OSError,ValueError):self.log('Saved pause record unavailable;completed outputs are retained.')
        self.update_pause_button()
    def resume_osw(self):
        state=getattr(self,'_pending_osw',None)
        if state:self.start_osw(state['method'],state.get('import_path'))
