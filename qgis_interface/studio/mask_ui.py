"""Two optional independent reviews,one intersected processing domain."""
from ...core.studio_adapters.runtime_paths import project_path
from pathlib import Path
from .qt_compat import QCheckBox,QComboBox,QDoubleSpinBox,QLabel,QFrame,QVBoxLayout,QDialog
from .ui_localization import InterfaceComboBox as QComboBox
from shapely.geometry import mapping
from ...core.studio_adapters import watermask
from .osw_bridge import polygon
from .osw_review import OswReviewDialog
from .median_display import title
from ...core.studio_adapters.engine import workflow
from ...core.studio_adapters.domain import intersection
class MaskMixin:
    def build_water_controls(self,layout):
        self.water_state=None;self._water_review_dialog=None;self.water_enabled=QCheckBox('Use Water Masking · optional');layout.addWidget(self.water_enabled)
        self.water_content=QFrame();body=QVBoxLayout(self.water_content);body.setContentsMargins(0,0,0,6);layout.addWidget(self.water_content)
        self.water_method=QComboBox();body.addWidget(self.water_method)
        self.water_threshold=QDoubleSpinBox();self.water_threshold.setRange(-1,1);self.water_threshold.setDecimals(3);self.water_threshold.setSingleStep(.01);self.water_threshold.setPrefix('NDWI > ');body.addWidget(self.water_threshold)
        self.water_generate=self.button(body,'Generate & review water masks',self.generate_water)
        self.water_status=QLabel('No water polygon accepted.');self.water_status.setWordWrap(True);body.addWidget(self.water_status)
        self.water_enabled.toggled.connect(self.mask_options_changed);self.water_method.currentIndexChanged.connect(self.water_method_changed)
        self.update_water_methods();self.water_content.setEnabled(False)
    def update_water_methods(self):
        if not hasattr(self,'water_method'):return
        current=self.water_method.currentData();self.water_method.blockSignals(True);self.water_method.clear()
        for key,label in watermask.available_methods(self.composites):self.water_method.addItem(label,key)
        index=self.water_method.findData(current);self.water_method.setCurrentIndex(max(0,index));self.water_method.blockSignals(False);self.water_method_changed()
    def water_method_changed(self,*args):self.water_threshold.setVisible(self.water_method.currentData()=='manual')
    def mask_options_changed(self,*args):
        if not self.water_enabled.isChecked() and not self.osw_enabled.isChecked():self.clear_reset_stale(4)
        if hasattr(self,'water_content'):self.water_content.setEnabled(self.water_enabled.isChecked())
        if hasattr(self,'osw_content'):self.osw_content.setEnabled(self.osw_enabled.isChecked())
        if hasattr(self,'processing_osw') and hasattr(self,'osw_enabled'):self.processing_osw.setChecked(self.osw_enabled.isChecked())
        self.update_processing_domain()
        if hasattr(self,'processing_run'):self.processing_update()
        if hasattr(self,'refresh_continue'):self.refresh_continue()
    def update_processing_domain(self):
        if not hasattr(self,'water_enabled') or not hasattr(self,'osw_enabled') or not self.area:return
        use_water=self.water_enabled.isChecked();use_osw=self.osw_enabled.isChecked();self._domain_error=None
        if use_water and not (self.water_state or {}).get('accepted') or use_osw and not (self.osw_state or {}).get('accepted'):
            self.map.set_domain(None)
            if hasattr(self,"refresh_continue"):self.refresh_continue()
            return
        data=dict(area=self.area.wgs84,composites=self.composites,water=self.water_state,osw=self.osw_state)
        try:
            domain=intersection(data,self.project,use_water=use_water,use_osw=use_osw);self.map.set_domain(mapping(domain))
        except (OSError,ValueError,KeyError) as error:self._domain_error=str(error);self.map.set_domain(None)
        if hasattr(self,"refresh_continue"):self.refresh_continue()
    def generate_water(self):
        if self.job:return
        reason=self.gate(4)
        if reason:self.info(reason);return
        method=self.water_method.currentData();threshold=self.water_threshold.value()
        if self.water_state and self.water_state.get('method')==method and self.water_state.get('threshold')==threshold and self.water_state.get('signature')==watermask.signature(self.composites,self.area):self.review_water();return
        from ...core.studio_adapters.spectral_medians import complete_months
        from ...core.studio_adapters.roi_acquisition import area_folder
        from ...core.studio_adapters.runtime_paths import imagery_spectral_dir
        records=list(self.composites);items=list(self.items);area=self.area;project=self.project
        from ...core.studio_adapters.mask_process import run_isolated
        def work(log,cancel):
            return run_isolated('water_generate',{'records':records,'items':items,'area':area,'root':str(area_folder(project,area)),'spectral_output':str(imagery_spectral_dir(project)),'output':str(project_path(project, 'derived/water')),'method':method,'threshold':threshold},log,cancel)
        def ready(result):
            self.composites=result['records'];self.water_state=result['state'];self.water_status.setText('Water masks ready. Review and accept one polygon for all months.');self.review_water()
        self.run_job(work,ready,operation='generate_water')
    def review_water(self):
        if not self.water_state:return
        if self._water_review_dialog:self._water_review_dialog.close()
        state=self.water_state;dialog=OswReviewDialog(state['candidates'],state.get('accepted',False) and '4' not in self._reset_stale,self,kind='water');self._water_review_dialog=dialog
        dialog.setWindowTitle('Water Masking review')
        labels=dialog.findChildren(QLabel)
        if labels:labels[0].setText('Review the water extent for every month,then accept ONE polygon to use for all months. OSW has its own separate acceptance.')
        for radio,row in zip(dialog.radios,state['candidates']):radio.setText(('Shared water polygon · ' if state.get('accepted') else 'Use water polygon from ')+title(row['record']))
        dialog.accept_button.setText('Accepted · shared water polygon' if state.get('accepted') and '4' not in self._reset_stale else 'Accept one water polygon for all months')
        def preview(row):self.preview_median(row['record']);self.map.set_water(polygon(row['polygon_path']))
        dialog.previewRequested.connect(preview)
        def accept(candidate):
            try:self.water_state=watermask.accept(state,candidate,self.composites,self.area)
            except (OSError,ValueError) as error:self.info(str(error));return
            self.water_status.setText('Accepted · one shared water polygon.');self.map.set_water(polygon(self.water_state['polygon_path']));self.update_processing_domain();self.masks_reviewed_after_reset();self.save_project(silent=True);dialog.accept()
        dialog.candidateAccepted.connect(accept);dialog.show()
    def invalidate_water(self):
        if not hasattr(self,'water_state'):return
        self.water_state=None
        if hasattr(self,'water_status'):self.water_status.setText('Monthly inputs changed;review Water Masking again.')
        if hasattr(self,'map'):self.map.set_water(None);self.map.set_domain(None)
