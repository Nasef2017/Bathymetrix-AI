"""ICESat-2 or immutable local survey snapshot; one explicit active training source."""
import json,hashlib
from pathlib import Path
from .qt_compat import QFrame,QHBoxLayout,QPushButton,QVBoxLayout,QLabel,QFileDialog,QTimer
from .compact_controls import ReadableComboBox
class ReferenceMixin:
    def _get_shared_sr_auth_manager(self):
        try:
            from ...authentication.sliderule_auth_manager import get_auth_manager
            return get_auth_manager()
        except Exception:
            try:
                from authentication.sliderule_auth_manager import get_auth_manager
                return get_auth_manager()
            except Exception:
                return None

    def build_sr_github_auth_card(self, layout):
        card = QFrame()
        card.setObjectName("studioGitHubAuthCard")
        card.setStyleSheet("QFrame#studioGitHubAuthCard {background:#f8fafc;border:1px solid #cbd6e3;border-radius:5px;padding:6px}")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(4)
        top = QHBoxLayout()
        title = QLabel("SlideRule Earth GitHub Access")
        title.setStyleSheet("font-weight:700;color:#153d69")
        self.sr_auth_btn = QPushButton("Connect with GitHub")
        self.sr_auth_btn.clicked.connect(self.connect_github_auth)
        top.addWidget(title, 1)
        top.addWidget(self.sr_auth_btn, 0)
        lay.addLayout(top)
        self.sr_auth_status = QLabel("Checking GitHub session status...")
        self.sr_auth_status.setWordWrap(True)
        self.sr_auth_status.setStyleSheet("font-size:11px;color:#475569")
        lay.addWidget(self.sr_auth_status)
        layout.addWidget(card)
        self.sr_auth_card = card
        mgr = self._get_shared_sr_auth_manager()
        if mgr is not None:
            mgr.statusChanged.connect(self.refresh_github_auth_status)
        self.sr_auth_timer = QTimer(self)
        self.sr_auth_timer.setInterval(1000)
        self.sr_auth_timer.timeout.connect(self.refresh_github_auth_status)
        self.sr_auth_timer.start()
        self.refresh_github_auth_status()
        return card

    def refresh_github_auth_status(self, *args):
        # get_valid_session itself emits statusChanged. Avoid re-entering this
        # slot while reading the shared session (including from Toolbox).
        if getattr(self, '_sr_status_refreshing', False):
            return
        self._sr_status_refreshing = True
        try:
            self._render_github_auth_status()
        finally:
            self._sr_status_refreshing = False

    def _render_github_auth_status(self):
        mgr = self._get_shared_sr_auth_manager()
        session = mgr.get_valid_session() if mgr is not None else None
        connected = session is not None
        label = "Connected" if connected else "Not Connected"
        color = "#1E8449" if connected else "#7F8C8D"
        account = getattr(session, "account", "") if connected else ""
        detail = (f"SlideRule Earth · {account} · shared with Processing Toolbox" if connected
                  else "Connect with GitHub to download ICESat-2 ATL24.")
        if hasattr(self, "sr_header_status"):
            self.sr_header_status.setText("● " + label)
            self.sr_header_status.setStyleSheet(
                f"QToolButton {{color:{color};font-size:11px;font-weight:700;border:1px solid transparent;padding:3px 4px}} "
                "QToolButton:hover {background:#edf3fa;border-color:#b9cce0;border-radius:3px} "
                "QToolButton:focus {border-color:#176fc0;border-radius:3px}")
            action = "Click to manage or reconnect your GitHub session." if connected else "Click to connect with GitHub."
            self.sr_header_status.setToolTip(detail + "\n" + action)
            self.sr_header_status.setAccessibleName("SlideRule Earth: " + label)
            self.sr_header_status.setAccessibleDescription(action)
        if hasattr(self, "sr_auth_status"):
            self.sr_auth_status.setText("● " + label)
            self.sr_auth_status.setStyleSheet(f"font-size:12px;color:{color};font-weight:700")
            self.sr_auth_status.setToolTip(detail)
            self.sr_auth_btn.setText("Reconnect GitHub" if connected else "Connect with GitHub")

    def connect_github_auth(self) -> bool:
        mgr = self._get_shared_sr_auth_manager()
        if mgr is None:
            self.info("SlideRule GitHub authentication module is unavailable.")
            return False
        try:
            try:
                from ...authentication.sliderule_auth_dialog import SlideRuleDeviceAuthDialog
            except Exception:
                from authentication.sliderule_auth_dialog import SlideRuleDeviceAuthDialog
            dlg = SlideRuleDeviceAuthDialog(mgr, self)
            dlg.exec()
        except Exception as exc:
            self.info(f"GitHub authentication dialog error: {exc}")
        self.refresh_github_auth_status()
        return mgr.get_valid_session() is not None

    def insitu_settings_changed(self,*args):
        if self.is_insitu() and self.atl:self.points_approved=False;self.update_insitu_state()
    def is_insitu(self):return hasattr(self,'reference_source') and self.reference_source.currentData()=='insitu'
    def source_label(self):return 'In-situ' if self.is_insitu() else 'ICESat-2'
    def build_reference_controls(self,layout):
        self._reference_sources={};self._active_source='icesat2';self.reference_source=ReadableComboBox();self.reference_source.addItem('ICESat-2','icesat2');self.reference_source.addItem('In-situ measurements','insitu');layout.addWidget(QLabel('Training points source'));layout.addWidget(self.reference_source)
        from .analysis_ui import PointForm
        self.insitu_panel=QFrame();body=QVBoxLayout(self.insitu_panel);body.setContentsMargins(0,0,0,0);self.button(body,'Add In-situ points…',self.add_insitu);self.insitu_form=PointForm(self);self.insitu_form.file.setText('No In-situ source added');body.addWidget(self.insitu_form);self.insitu_form.hide();body.addWidget(QLabel('Training weight: 1 for every point. No date or confidence filter.'));self.insitu_load=self.button(body,'Load In-situ points',self.load_insitu);layout.addWidget(self.insitu_panel);self.insitu_panel.hide();self.reference_source.currentIndexChanged.connect(self.reference_source_changed)
        for widget in (self.insitu_form.field,self.insitu_form.x,self.insitu_form.y,self.insitu_form.convention,self.insitu_form.datum):widget.currentIndexChanged.connect(self.insitu_settings_changed)
        self.insitu_form.confirm.toggled.connect(self.insitu_settings_changed);self.insitu_form.crs.textChanged.connect(self.insitu_settings_changed)
    def reference_visibility(self):
        if not hasattr(self,'_ice_controls'):return
        local=self.is_insitu();self.insitu_panel.setVisible(local)
        for widget in self._ice_controls:widget.setVisible(not local)
        self.date_window_toolbar.setVisible(self.index==3 and not local);self.confidence_toolbar.setVisible(self.index==3 and not local)
        if self.index==3 and not local and hasattr(self,'bottom_split'):
            sizes=self.bottom_split.sizes()
            if len(sizes)==2 and 20<=sizes[1]<76:
                self.bottom_split.setSizes([max(200,sizes[0]-(76-sizes[1])),76])
    def reference_source_changed(self,*args):
        if self.job:return
        if self.atl:self._reference_sources[self._active_source]=self.atl
        self._active_source=self.reference_source.currentData();self.atl=self._reference_sources.get(self._active_source);self.points_approved=False;self._date_filter_range=None;self._date_filter_source=None
        self.filter_on.setChecked(not self.is_insitu());self._atl_query_signature=(self.atl or {}).get('query_signature')
        if self.atl:
            self.threshold.blockSignals(True);self.threshold.setValue(1 if self.is_insitu() else self.loaded_confidence_minimum() or .9);self.threshold.blockSignals(False)
        self.reference_visibility();self.filter_points();self.refresh_continue();self.save_project(silent=True)
    def restore_reference_controls(self,data):
        kind=(data.get('atl') or {}).get('source_kind',data.get('point_source_kind','icesat2'));self.reference_source.blockSignals(True);self.reference_source.setCurrentIndex(1 if kind=='insitu' else 0);self.reference_source.blockSignals(False);self._active_source=self.reference_source.currentData();self._reference_sources=data.get('reference_sources') or {};self.insitu_form.restore(data.get('insitu_form'));self.insitu_form.setVisible(bool(self.insitu_form.source));self.reference_visibility()
    def add_insitu(self):
        path,_=QFileDialog.getOpenFileName(self,'Add In-situ training points',str(self.project),'Point files (*.shp *.gpkg *.csv)')
        if not path:return
        try:
            from ...core.studio_adapters.engine import workflow
            from ...core.studio_adapters.control_points import describe,file_identity
            desc=describe(path);self.insitu_form.set_source(dict(path=str(Path(path).resolve()),identity=file_identity(path),fields=desc['fields'],format=desc['format'],source_crs=desc['crs']));self.insitu_form.show();self.save_project(silent=True)
        except (OSError,ValueError) as error:self.info(str(error))
    def load_insitu(self):
        if self.job or not self.is_insitu():return
        if not self.area:self.info('Select the study area first.');return
        try:spec=self.insitu_form.spec()
        except ValueError as error:self.info(str(error).replace('validation','reference'));return
        from .studio_widget import ROOT
        from .processing_task import run_processing
        project=self.project
        def work(log,cancel):return run_processing(project,ROOT,log,cancel,dict(analysis_mode='insitu',payload={'spec':spec},event=lambda e:log.progress(e),cancel_message='Cancelling point import;source preserved.'))
        def ready(result):
            if result.get('cancelled') or result.get('paused'):return
            status=json.loads((Path(result['run'])/'status.json').read_text(encoding='utf-8'));self.atl=status['data'];self.atl['gui_form_fingerprint']=hashlib.sha256(json.dumps(self.insitu_form.state(),sort_keys=True).encode()).hexdigest();self._reference_sources['insitu']=self.atl;self._atl_query_signature=self.atl['query_signature'];self._date_filter_range=None;self._date_filter_source=None;self.points_approved=False;self.filter_on.setChecked(False);self.threshold.blockSignals(True);self.threshold.setValue(1);self.threshold.blockSignals(False);self.filter_points();self.log('Loaded '+str(self.atl['count'])+' In-situ points; training weight1 each. Rejected invalid rows: '+str(status['rejected_count'])+'. Review then Accept. Datum: '+status['datum_conversion'].get('route','recorded'))
        self.run_job(work,ready,operation='import_reference')
    def insitu_covers_review(self):
        if not self.atl or self.atl.get('source_kind')!='insitu' or not self.area:return False
        from ...core.studio_adapters.engine import workflow
        from ...core.studio_adapters.in_situ import signature
        if self.atl.get('gui_form_fingerprint') and self.atl['gui_form_fingerprint']!=hashlib.sha256(json.dumps(self.insitu_form.state(),sort_keys=True).encode()).hexdigest():return False
        return self.atl.get('query_signature')==signature(self.area.wgs84,self.area.epsg,self.atl.get('dataset_id'))
    def update_insitu_state(self):
        n=len(self.accepted());current=self.insitu_covers_review();accepted=current and n>0 and self.points_approved and '3' not in self._reset_stale;self.accept_points_button.setEnabled(current and n>0 and self.job is None and not accepted);self.accept_points_button.setText('Accepted' if accepted else 'Accept points');self.accept_points_button.setStyleSheet('background:white;color:#20344c' if accepted else 'background:#176fc0;color:white');self.ice_status.setText(('Accepted: ' if accepted else 'Loaded: ')+str(n)+' In-situ points · Training weight: 1 each' if current else 'Add points,choose height field and datum,then Load and Accept.');self.reference_visibility()
        if hasattr(self,'analysis_result'):self.analysis_guard()
        self.refresh_continue()
    def accept_insitu(self):
        if self.job or not self.insitu_covers_review():self.info('Load the In-situ source for the current study area first.');return
        try:
            from ...core.studio_adapters.engine import workflow
            from ...core.studio_adapters.in_situ import inspect
            inspect({'atl':self.atl,'area':self.area.wgs84,'epsg':self.area.epsg,'filter_on':False,'point_date_filter':None},self.project.resolve())
            from ...core.studio_adapters.providers import json_atomic
            from ...core.studio_adapters.runtime_paths import accepted_selection_path
            sel_path=accepted_selection_path(self.project,'insitu');sel_path.parent.mkdir(parents=True,exist_ok=True)
            json_atomic(sel_path,dict(source=self.atl['path'],source_kind='insitu',query_signature=self._atl_query_signature,selection_signature=self.ice_selection_signature(),point_date_filter=None,threshold=None,project_crs='EPSG:'+str(self.area.epsg),row_indices=[r[0] for r in self.accepted()],weight_policy='uniform1'))
            self.clear_reset_stale(3);self.points_approved=True;self.update_insitu_state();self.log('Accepted '+str(self.atl['count'])+' In-situ training points; sample weight=1 each.');self.save_project(silent=True)
        except (OSError,ValueError,KeyError) as error:self.info(str(error))
