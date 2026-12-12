from ...core.studio_adapters.runtime_paths import project_path
from collections import deque
from .ui_localization import Localizer,FlowLayout,text as ui_text
from .reference_ui import ReferenceMixin
from .median_layers import MedianLayersMixin
from .reset_ui import ResetMixin
from .identify_ui import IdentifyMixin
from .correction_ui import CorrectionMixin
from .analysis_ui import AnalysisMixin
from .display_style import action_style
import hashlib
import calendar
import datetime as dt
import json
import os
import re
import sys
import threading
import inspect
import time
import math
from pathlib import Path
from .qt_compat import Qt, QObject, Signal, QRunnable, QThreadPool,QTimer,QDate
from .qt_compat import QDesktopServices,QImage,QPixmap,QFontDatabase,QFont,QTextCursor,QSignalBlocker
from .qt_compat import QUrl
from .qt_compat import (QApplication,QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QGridLayout,
    QPushButton,QLabel,QComboBox,QTextEdit,QStackedWidget,QSplitter,QFileDialog,QMessageBox,
    QTabWidget,QMenu,QLayout,QFrame,QSizePolicy,QSlider,QProgressBar,QTableWidget,QTableWidgetItem,QCheckBox,QDoubleSpinBox,QDateEdit,QScrollArea,QDialog,QLineEdit)
from .ui_localization import InterfaceComboBox as QComboBox,InterfaceTabWidget as QTabWidget
from . import __version__
from ...core.studio_adapters.geo import area_from_geometry,load_area
from .map_widget import MapWidget
from .scenes import SceneBrowser,cloud_percent,scene_key
from ...core.studio_adapters.noaa import fetch_ranking
from ...core.studio_adapters.coverage import annotate,eligible
from ...core.studio_adapters import providers
from ...core.studio_adapters.products import product_label
from ...core.studio_adapters.progress import SliceLog
from ...core.studio_adapters.roi_acquisition import download_roi,area_folder,deduplicate
from ...core.studio_adapters.sr_fallback import download_with_fallback
from .date_window import DateWindowSlider
from .processing_ui import ProcessingMixin
from .mask_ui import MaskMixin
from .layers import LayersPanel
from .compact_controls import ReadableComboBox as QComboBox
from .pause_ui import PauseMixin
from ...core.studio_adapters.engine import workflow
from ...core.studio_adapters.checkpoint import Paused

from ...core.studio_adapters.runtime_paths import workspace
ROOT=workspace()
LANGUAGES={'English':'en','العربية':'ar','Français':'fr','Kiswahili':'sw','日本語':'ja','中文':'zh','Italiano':'it','Ελληνικά':'el'}
STEPS={
'en':['Study area','Water clarity','Imagery & sources','ICESat-2 coverage','Point quality','Shallow water','Processing','Control points','Reports & validation'],
'ar':['منطقة الدراسة','صفاء المياه','الصور والمصادر','تغطية ICESat-2','جودة النقاط','المياه الضحلة','المعالجة','نقاط التحكم','التقارير والتحقق'],
'fr':['Zone d’étude','Clarté de l’eau','Images et sources','Couverture ICESat-2','Qualité des points','Eaux peu profondes','Traitement','Points de contrôle','Rapports et validation'],
'sw':['Eneo la utafiti','Uwazi wa maji','Picha na vyanzo','Ufunikaji wa ICESat-2','Ubora wa pointi','Maji mafupi','Uchakataji','Pointi za udhibiti','Ripoti na uthibitishaji'],
'ja':['調査範囲','水の透明度','画像と取得元','ICESat-2 カバレッジ','点の品質','浅海域','処理','基準点','レポートと検証'],
'zh':['研究区域','水体透明度','影像与来源','ICESat-2 覆盖','点质量','浅水区','处理','控制点','报告与验证'],
'it':['Area di studio','Limpidezza dell’acqua','Immagini e fonti','Copertura ICESat-2','Qualità dei punti','Acque basse','Elaborazione','Punti di controllo','Rapporti e validazione'],
'el':['Περιοχή μελέτης','Διαύγεια νερού','Εικόνες και πηγές','Κάλυψη ICESat-2','Ποιότητα σημείων','Ρηχά νερά','Επεξεργασία','Σημεία ελέγχου','Αναφορές και επαλήθευση']}

# D030: merge former coverage/quality pages into one query/review step.
for code,labels in STEPS.items():
    labels[3]={'en':'Reference points','ar':'نقاط المرجع','fr':'Points de référence','sw':'Pointi za marejeo','ja':'参照点','zh':'参考点','it':'Punti di riferimento','el':'Σημεία αναφοράς'}[code]
    labels.pop(4)

class Signals(QObject):
    log=Signal(str);result=Signal(object);error=Signal(str);finished=Signal();progress=Signal(object);timing=Signal(object);paused=Signal()

class Reporter:
    def __init__(self,signals,pause_requested=lambda:False):self.signals=signals;self.pause_requested=pause_requested
    def __call__(self,message):self.signals.log.emit(message)
    def progress(self,data):self.signals.progress.emit(data)

class Job(QRunnable):
    def __init__(self,fn):super().__init__();self.fn=fn;self.signals=Signals();self.cancel=threading.Event();self.pause_event=threading.Event();self.is_bridge=False;self.pause_supported=False;self.controller=None;self.operation='';self.outcome='completed';self.error_message=''
    def should_stop(self):
        if self.cancel.is_set():return True
        if self.controller is not None and self.controller.is_cancel_requested():return True
        if self.pause_event.is_set() and not self.is_bridge:raise Paused('User requested pause')
        return False
    def run(self):
        self.started_perf=time.perf_counter();started=dt.datetime.now(dt.timezone.utc).isoformat();self.outcome='completed';self.error_message=''
        try:
            result=self.fn(Reporter(self.signals,self.pause_event.is_set),self.should_stop)
            if isinstance(result,dict) and result.get('cancelled'):
                self.outcome='cancelled';self.signals.result.emit(result)
            elif isinstance(result,dict) and result.get('paused'):
                self.outcome='paused';self.signals.paused.emit()
            else:self.signals.result.emit(result)
        except Paused:
            self.outcome='paused';self.signals.paused.emit()
        except InterruptedError:
            self.outcome='cancelled'
        except Exception as e:
            if self.cancel.is_set() or (self.controller is not None and self.controller.is_cancel_requested()):
                self.outcome='cancelled'
            else:
                self.outcome='failed';self.error_message=str(e);self.signals.error.emit(str(e))
        finally:
            if self.cancel.is_set():self.outcome='cancelled'
            self.signals.timing.emit({'started_at':started,'ended_at':dt.datetime.now(dt.timezone.utc).isoformat(),
                'duration_seconds':time.perf_counter()-self.started_perf,'status':self.outcome})
            self.signals.finished.emit()

class Window(QMainWindow,ProcessingMixin,MaskMixin,PauseMixin,MedianLayersMixin,ResetMixin,IdentifyMixin,CorrectionMixin,AnalysisMixin,ReferenceMixin):
    _exec_snapshot_signal=Signal(object)
    def __init__(self,project_folder=None):
        from ...core.execution_control import ExecutionController
        super().__init__();self.setWindowTitle('Bathymetrix-AI Studio');self.resize(1440,900)
        self._exec_controller=ExecutionController(operation_id='bathymetrix_studio',operation_name='Bathymetrix-AI Studio',wait_on_pause=True)
        self._exec_snapshot_signal.connect(self._on_exec_snapshot_gui)
        self._exec_controller.subscribe(self._on_exec_snapshot_worker)
        from ...core.studio_adapters.runtime_paths import new_project_path
        self.project=Path(project_folder).resolve() if project_folder else new_project_path()
        self._paused_info=None;self._resuming=False;self._pending_osw=None;self.ready_composite_mode=False;self.deep_reference=None;self.osw_state=None;self._osw_review_dialog=None;self._osw_preview=None;self._pending_mask_preview=None;self.median_preview_result=None;self.median_preview_visible=False;self._median_review_dialog=None;self._atl_query_signature=None;self.area=None;self.items=[];self.files=[];self.atl=None;self.job=None;self.months=[];self.index=0;self.composites=[];self._mask_only_review=False;self.reviewed=False;self.local_registered=False
        self.noaa_result=None;self.preview_item=None;self.preview_job=None;self.preview_generation=0;self.pending_preview=None;self._closing=False;self._job_error=False;self._preview_error=False;self.preview_suspended=False;self.last_preview_key=None
        self.project.mkdir(parents=True,exist_ok=True)
        from ...core.studio_adapters.folder_layout import write_guide
        write_guide(self.project)
        main=QWidget();self.setCentralWidget(main);main.setMinimumSize(0,0);outer=QVBoxLayout(main);outer.setContentsMargins(0,0,0,0);outer.setSizeConstraint(QLayout.SetNoConstraint)
        split=QSplitter();self.main_split=split;split.setChildrenCollapsible(False);split.setHandleWidth(7);outer.addWidget(split,1)

        # --- Left Panel: Workflow Steps, Parameter Pages, Layers & Step Navigation ---
        self.left_panel=QWidget();self.left_panel.setObjectName('BathymetrixStudioLeftPanel');self.left_panel.setMinimumWidth(220);self.left_panel.setSizePolicy(QSizePolicy.Preferred,QSizePolicy.Expanding)
        side=QVBoxLayout(self.left_panel);side.setContentsMargins(6,6,6,6);side.setSpacing(6)
        step_row=FlowLayout();self.step_buttons=[]
        for i in range(8):
            b=QPushButton(str(i+1));b.setFixedSize(32,28);b.clicked.connect(lambda checked=False,n=i:self.go(n));step_row.addWidget(b);self.step_buttons.append(b)
        side.addLayout(step_row)
        self.title=QLabel();self.title.setWordWrap(True);self.title.setMinimumWidth(0);self.title.setStyleSheet('font-weight:600;color:#153d69');self.title.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred);side.addWidget(self.title)
        left_actions=FlowLayout();self.build_export_controls(left_actions);self.build_reset_controls(left_actions);side.addLayout(left_actions)
        self.sidebar_tabs=QTabWidget();self.pages=QStackedWidget();self.sidebar_tabs.addTab(self.pages,"Steps");side.addWidget(self.sidebar_tabs,1)
        nav=QHBoxLayout();back=QPushButton('Back');back.clicked.connect(lambda:self.go(max(0,self.index-1)));self.next=QPushButton('Continue');action_style(self.next);self.next.clicked.connect(self.advance_or_export)
        nav.addWidget(back);nav.addWidget(self.next);side.addLayout(nav)

        # --- Center Panel: Large Interactive Map, Toolbars & Profile Split ---
        self.center_panel=QWidget();self.center_panel.setObjectName('BathymetrixStudioCenterPanel');self.center_panel.setMinimumSize(0,0);self.center_panel.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Expanding)
        center_layout=QVBoxLayout(self.center_panel);center_layout.setContentsMargins(4,4,4,4);center_layout.setSpacing(4)
        self.center_toolbar=QFrame();self.center_toolbar.setObjectName('BathymetrixStudioCenterBar');self.center_toolbar.setStyleSheet('#BathymetrixStudioCenterBar {background:#ffffff;border:1px solid #d5dfeb;border-radius:4px}')
        cbar=QHBoxLayout(self.center_toolbar);cbar.setContentsMargins(6,3,6,3);cbar.setSpacing(6)
        tool_actions=QHBoxLayout();tool_actions.setContentsMargins(0,0,0,0);tool_actions.setSpacing(6);cbar.addLayout(tool_actions)
        cbar.addStretch(1)
        self._exit_studio_callback=None
        center_layout.addWidget(self.center_toolbar)

        self.profile_split=QSplitter(Qt.Vertical);self.profile_split.setChildrenCollapsible(True);self.profile_split.setHandleWidth(7);center_layout.addWidget(self.profile_split,1)
        map_pane=QWidget();map_pane.setMinimumHeight(0);middle=QVBoxLayout(map_pane);self.center_layout=middle;middle.setContentsMargins(0,0,0,0);middle.setSpacing(3);self.profile_split.addWidget(map_pane)
        self.map=MapWidget(ROOT/'10_User_Projects'/'_cache');self.layers_panel=LayersPanel(self.map);self.sidebar_tabs.addTab(self.layers_panel,'Layers');self.map.polygonDrawn.connect(self.accept_geometry);self.map.deepReferenceDrawn.connect(self.accept_deep_reference);self.map.notice.connect(self.log)
        if hasattr(self.map,'backendChanged'):
            self.map.backendChanged.connect(self._on_map_backend_changed)
            self._on_map_backend_changed(self.map.active_backend)
        self.build_info_controls(tool_actions)
        self.scene_split=QSplitter(Qt.Vertical);self.scene_split.setChildrenCollapsible(True);self.scene_split.setHandleWidth(7);self.scene_split.setMinimumHeight(0);self.scene_split.addWidget(self.map)
        self.scene_panel=SceneBrowser();self.scene_panel.setVisible(False);self.scene_split.addWidget(self.scene_panel);self.scene_split.setStretchFactor(0,3);self.scene_split.setStretchFactor(1,2);self.scene_split.setSizes([440,310])
        self.bottom_split=QSplitter(Qt.Vertical);self.bottom_split.setChildrenCollapsible(True);self.bottom_split.setHandleWidth(7);self.bottom_split.setMinimumHeight(0)
        self.bottom_split.addWidget(self.scene_split)
        self.bottom_tray=QScrollArea();self.bottom_tray.setObjectName('BathymetrixStudioBottomBar');self.bottom_tray.setFrameShape(QFrame.NoFrame);self.bottom_tray.setWidgetResizable(True);self.bottom_tray.setMinimumHeight(0)
        bottom_inner=QWidget();self.bottom_layout=QVBoxLayout(bottom_inner);self.bottom_layout.setContentsMargins(2,2,2,2);self.bottom_layout.setSpacing(2)
        self.map_status=QLabel('Draw or import a study area. Wheel: zoom · Drag: pan');self.map_status.setWordWrap(True);self.bottom_layout.addWidget(self.map_status)
        self.bottom_tray.setWidget(bottom_inner);self.bottom_split.addWidget(self.bottom_tray);self.bottom_split.setStretchFactor(0,1);self.bottom_split.setStretchFactor(1,0);self.bottom_split.setSizes([520,44])
        middle.addWidget(self.bottom_split,1)
        self.scene_panel.previewRequested.connect(self.preview_scene);self.scene_panel.selectionChanged.connect(self.scene_selection_changed)
        self.scene_panel.cloudChanged.connect(self.cloud_changed)
        self.osw_review_timer=QTimer(self);self.osw_review_timer.setSingleShot(True);self.osw_review_timer.timeout.connect(self.review_osw)
        self.preview_timer=QTimer(self);self.preview_timer.setSingleShot(True);self.preview_timer.timeout.connect(self.refresh_preview)
        self.map.viewChanged.connect(self.schedule_scene_preview)
        self.median_toolbar=QFrame();median_bar=QHBoxLayout(self.median_toolbar);self.median_label=QLabel('Monthly Median');median_bar.addWidget(self.median_label,1)
        self.median_toggle=QPushButton('Preview');self.median_toggle.setCheckable(True);self.median_toggle.clicked.connect(lambda:self.preview_median(self.median_preview_result) if self.median_preview_result else None);median_bar.addWidget(self.median_toggle)
        self.median_scl_button=QPushButton('SCL: Off');self.median_scl_button.setCheckable(True);self.median_scl_button.setMaximumWidth(90);self.median_scl_button.toggled.connect(self.scl_changed);median_bar.addWidget(self.median_scl_button);self.median_scl_button.hide()
        median_back=QPushButton('Back to Median review');median_back.clicked.connect(self.review_previews);median_bar.addWidget(median_back);middle.insertWidget(0,self.median_toolbar);self.median_toolbar.hide()
        self.osw_toolbar=QFrame();osw_bar=QHBoxLayout(self.osw_toolbar);self.osw_map_label=QLabel('OSW polygon');osw_bar.addWidget(self.osw_map_label,1);osw_back=QPushButton('Back to OSW review');osw_back.clicked.connect(self.review_osw);osw_bar.addWidget(osw_back);middle.insertWidget(0,self.osw_toolbar);self.osw_toolbar.hide()

        # --- Right Panel: Compact Global Header, Execution Monitoring, Process Log & Controls ---
        self.right_panel=QWidget();self.right_panel.setObjectName('BathymetrixStudioRightPanel');self.right_panel.setMinimumSize(230,0);self.right_panel.setSizePolicy(QSizePolicy.Preferred,QSizePolicy.Expanding)
        right=QVBoxLayout(self.right_panel);right.setContentsMargins(5,5,5,5);right.setSpacing(4)
        self.header_frame=QFrame();self.header_frame.setObjectName('BathymetrixStudioHeader');hdr=QVBoxLayout(self.header_frame);hdr.setContentsMargins(5,4,5,4);hdr.setSpacing(2)
        brand_row=QHBoxLayout();brand_row.setContentsMargins(0,0,0,0);brand_row.setSpacing(4)
        brand=QLabel('Bathymetrix-AI Studio');brand.setCursor(Qt.PointingHandCursor);brand.setToolTip('About Bathymetrix-AI Studio');from .branding import about as _about_studio;brand.mousePressEvent=lambda event:_about_studio(self);brand.setStyleSheet('font-size:13px;font-weight:700;color:#153d69');brand.setMinimumWidth(0);brand_row.addWidget(brand,1)
        from .qt_compat import QToolButton
        self.more_actions_button=QToolButton();self.more_actions_button.setText('Actions');self.more_actions_button.setPopupMode(QToolButton.InstantPopup);self.more_actions_button.setToolTip('Project, libraries and workspace layout actions')
        self.actions_menu=QMenu(self.more_actions_button);self.more_actions_button.setMenu(self.actions_menu)
        self.sr_header_status=QToolButton();self.sr_header_status.setText('● Not Connected');self.sr_header_status.setProperty('_ui_skip',True)
        self.sr_header_status.setObjectName('studioConnectionButton');self.sr_header_status.setAutoRaise(True)
        self.sr_header_status.setCursor(Qt.PointingHandCursor);self.sr_header_status.setAccessibleName('SlideRule Earth connection')
        self.sr_header_status.clicked.connect(self.connect_github_auth)
        brand_row.addWidget(self.sr_header_status)
        brand_row.addWidget(self.more_actions_button);hdr.addLayout(brand_row)
        for label,fn in [('New project',self.new_project),('New project in folder…',self.new_project_in_folder),('Open project',self.open_project),('Save project',self.save_project),('Open containing folder',self.open_storage),('Export portable copy…',self.export_portable_copy),('Libraries',self.libraries)]:
            act=self.actions_menu.addAction(label);act.triggered.connect(fn)
        self.actions_menu.addSeparator()
        storage_action=self.actions_menu.addAction('Cache and storage location…');storage_action.triggered.connect(self.choose_storage_location)
        guide_action=self.actions_menu.addAction('Outputs and cache guide…');guide_action.triggered.connect(self.open_folder_guide)
        from .documentation import show_docs
        self.docs_action=self.actions_menu.addAction('Docs and key references…');self.docs_action.triggered.connect(lambda:show_docs(self))
        self._reset_layout_callback=None
        self.reset_layout_action=self.actions_menu.addAction('Reset Studio Layout');self.reset_layout_action.triggered.connect(lambda:self._reset_layout_callback() if self._reset_layout_callback else None)
        self.toggle_qgis_map_action=self.actions_menu.addAction('Return to QGIS Map');self.toggle_qgis_map_action.triggered.connect(lambda:self._exit_studio_callback() if self._exit_studio_callback else None)
        right.addWidget(self.header_frame)

        # Execution Monitor Card (compact so bottom controls remain visible at all window heights)
        self.monitor_card=QFrame();self.monitor_card.setObjectName('BathymetrixStudioMonitorCard');self.monitor_card.setStyleSheet('#BathymetrixStudioMonitorCard {background:#ffffff;border:1px solid #d5dfeb;border-radius:5px}')
        mon=QVBoxLayout(self.monitor_card);mon.setContentsMargins(6,4,6,4);mon.setSpacing(2)
        mon_top=QHBoxLayout();mon_top.setSpacing(4);self.mon_operation_label=QLabel('Idle');self.mon_operation_label.setStyleSheet('font-weight:600;color:#153d69;font-size:12px');self.mon_operation_label.setMinimumWidth(0);mon_top.addWidget(self.mon_operation_label,1)
        self.elapsed_label=QLabel('00:00 / Σ 00:00');self.elapsed_label.setStyleSheet('font-size:11px');self.elapsed_label.setAlignment(Qt.AlignRight|Qt.AlignVCenter);mon_top.addWidget(self.elapsed_label);mon.addLayout(mon_top)
        self.mon_stage_label=QLabel('Stage: — · Unit: —');self.mon_stage_label.setMinimumWidth(0);self.mon_stage_label.setStyleSheet('font-size:11px;color:#475569');mon.addWidget(self.mon_stage_label)
        self.mon_timing_detail=QLabel('Active: 00:00 · Paused: 00:00 · Total: 00:00');self.mon_timing_detail.setMinimumWidth(0);self.mon_timing_detail.setStyleSheet('font-size:11px;color:#475569');mon.addWidget(self.mon_timing_detail)
        right.addWidget(self.monitor_card)

        self.elapsed_timer=QTimer(self);self.elapsed_timer.setInterval(1000);self.elapsed_timer.timeout.connect(self.update_elapsed);self.elapsed_timer.start()
        self.logbox=QTextEdit();self.logbox.setReadOnly(True);self.logbox.setMinimumHeight(54);self.logbox.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Ignored)
        self.logbox.document().setMaximumBlockCount(4000)
        self._scroll_timer=QTimer(self);self._scroll_timer.setSingleShot(True);self._scroll_timer.setInterval(25);self._scroll_timer.timeout.connect(self._jump_log_to_bottom)
        self._last_progress_ui_ts=0.0;self._last_status_colors=None;self._cached_ledger=None
        self.analysis_tabs=QTabWidget();self.analysis_tabs.setMinimumHeight(82);self.analysis_tabs.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Ignored)
        self.analysis_tabs.addTab(self.logbox,"Process Log");right.addWidget(self.analysis_tabs,1)
        self.status=QLabel('Ready');self.status.setWordWrap(True);right.addWidget(self.status)
        self.progress_bar=QProgressBar();self.progress_bar.setTextVisible(False);self.progress_bar.setFixedHeight(7);self.progress_bar.hide();right.addWidget(self.progress_bar)
        pause_row=QHBoxLayout();pause_row.setContentsMargins(0,0,0,0);pause_row.setSpacing(4);self.pause_button=QPushButton('Pause');self.pause_button.setEnabled(False);self.pause_button.clicked.connect(self.pause_or_resume);pause_row.addWidget(self.pause_button)
        self.cancel=QPushButton('Cancel task');self.cancel.setEnabled(False);self.cancel.clicked.connect(self.cancel_job);pause_row.addWidget(self.cancel);right.addLayout(pause_row)

        split.addWidget(self.left_panel);split.addWidget(self.center_panel);split.addWidget(self.right_panel);split.setSizes([310,820,285])
        self.init_analysis(tool_actions)
        self.language_label=QLabel('Language');tool_actions.addWidget(self.language_label)
        self.language=QComboBox();self.language.setProperty('_ui_skip',True);self.language.setMinimumWidth(92);self.language.addItems(LANGUAGES);self.language.currentTextChanged.connect(self.translate);tool_actions.addWidget(self.language)
        self.build_pages()
        for label in self.pages.findChildren(QLabel):label.setWordWrap(True)
        self.ui_localizer=Localizer(self,(self.left_panel,self.center_panel,self.right_panel));self._ui_log_lines=deque(maxlen=4000)
        self.translate();self.go(0);self.log('Ready. COG ROI-only acquisition · clipped Float32 · outside study polygon is NoData.')
        try:
            from ...infrastructure.dependency_manager import check_startup_dependencies, find_dependency_issues, get_pip_install_command
            _dep_issues = find_dependency_issues(check_startup_dependencies())
            if _dep_issues:
                _missing_names = ', '.join(f'{r.spec.distribution} ({r.status})' for r in _dep_issues)
                _pip_cmd = get_pip_install_command(_dep_issues)
                self.log(f'WARNING: Missing or incompatible Python libraries: {_missing_names}')
                if _pip_cmd:
                    self.log(f'Install missing libraries with pip: {_pip_cmd}')
        except Exception:
            pass
    def page(self,description,scrollable=True):
        w=QWidget();layout=QVBoxLayout(w);label=QLabel(description);label.setWordWrap(True);layout.addWidget(label)
        if scrollable:
            layout.setSizeConstraint(QLayout.SetMinimumSize);scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setFrameShape(QFrame.NoFrame);scroll.setWidget(w);self.pages.addWidget(scroll)
        else:self.pages.addWidget(w)
        return layout
    def button(self,layout,text,fn):
        b=QPushButton(text);b.clicked.connect(fn);layout.addWidget(b)
        if text.startswith(('Accept','Run ')):action_style(b)
        return b
    def build_pages(self):
        p=self.page('Choose the study boundary on the map or import a georeferenced polygon. The processing UTM zone is selected automatically.')
        self.button(p,'Draw study polygon',self.map.draw_polygon);self.button(p,'Import polygon (.shp / GeoJSON)',self.import_area)
        self.reset_polygon_button=self.button(p,'Reset Polygon',self.reset_current_step)
        self.crs=QLabel('Processing CRS: not selected');self.crs.setWordWrap(True);p.addWidget(self.crs)
        p.addWidget(QLabel('Study year'));self.year=QComboBox();self.year.addItems([str(y) for y in range(2018,dt.date.today().year+1)]);self.year.setCurrentText(str(dt.date.today().year));self.year.currentTextChanged.connect(self.invalidate_noaa);p.addWidget(self.year)
        p.addStretch()
        p=self.page('NOAA / STAR monthly Kd490 from VIIRS on Suomi-NPP (~4 km). Rank by the area-weighted mean within your polygon, lowest first. This recommends months, not depth accuracy.',scrollable=True)
        self.count=QComboBox();self.count.addItems(['1','3','5','7','9','11']);self.count.setCurrentText('3');self.count.currentIndexChanged.connect(self.recommend_months);p.addWidget(QLabel('Monthly composite selection count'));p.addWidget(self.count)
        self.noaa_toolbar=QFrame();grid_bar=QHBoxLayout(self.noaa_toolbar);grid_bar.setContentsMargins(3,3,3,3)
        grid_bar.addWidget(QLabel('NOAA grid month'));self.noaa_grid_month=QComboBox();self.noaa_grid_month.currentIndexChanged.connect(self.show_noaa_cells);grid_bar.addWidget(self.noaa_grid_month)
        self.noaa_grid_status=QLabel();self.noaa_grid_status.setWordWrap(True);grid_bar.addWidget(self.noaa_grid_status,1);self.center_layout.insertWidget(0,self.noaa_toolbar);self.noaa_toolbar.hide()
        self.button(p,'Fetch NOAA & rank months',self.rank_water)
        self.button(p,'Use ready-made monthly composites…',self.use_ready_composites)
        self.noaa_status=QLabel('Choose a study area and year to check actual NOAA monthly availability.');self.noaa_status.setWordWrap(True);p.addWidget(self.noaa_status)
        grid=QGridLayout();self.month_checks=[]
        for i in range(12):
            c=QCheckBox(str(i+1)+" · "+calendar.month_abbr[i+1]);c.toggled.connect(self.month_selection_changed);c.clicked.connect(lambda checked=False,m=i+1:self.focus_noaa_month(m));c.setContextMenuPolicy(Qt.CustomContextMenu);c.customContextMenuRequested.connect(lambda pos,m=i+1,w=c:self.noaa_cell_menu(m,w,pos));grid.addWidget(c,i//3,i%3);self.month_checks.append(c)
        p.addLayout(grid);self.month_selection_status=QLabel();p.addWidget(self.month_selection_status);p.addWidget(QLabel('Recommended months are highlighted. Coverage is valid NOAA cell area / full study polygon. Months without data cannot be ranked.'));p.addStretch()
        p=self.page('Search and review scenes, then download only COG windows covering the study polygon. Exports are clipped Float32; outside the polygon is NoData.',scrollable=True)
        self.sensor=QComboBox();self.sensor.addItems(['Sentinel-2','Landsat 8','Landsat 9']);self.sensor.currentTextChanged.connect(self.invalidate_imagery);p.addWidget(self.sensor)
        self.provider=QComboBox();self.provider.addItems(list(providers.CATALOGS));self.provider.currentTextChanged.connect(self.invalidate_imagery);p.addWidget(self.provider)
        self.fallback=QCheckBox('Element84 fallback (Sentinel-2)');self.fallback.setChecked(True);p.addWidget(self.fallback)
        p.addWidget(QLabel('Surface Reflectance · Float32 · Study polygon only. All available COG bands keep native resolution; QA stays categorical. Verified 512×512 patches resume after interruption. Preview toggles cached RGB.'))
        self.search_button=self.button(p,'Search source scenes',self.search)
        self.download_button=self.button(p,'Download · ALL bands · ROI Float32',self.download)
        mask_row=QHBoxLayout();build=QPushButton('Build monthly Medians');build.setToolTip('Build all spectral monthly Medians locally at native band resolution; RGB remains a sensor-resolution map preview');build.clicked.connect(self.build_previews);mask_row.addWidget(build,1)
        self.scl_button=QPushButton('SCL: Off');self.scl_button.setCheckable(True);self.scl_button.setMaximumWidth(90);self.scl_button.setToolTip('Optional Sentinel-2 SCL cloud/quality mask. Off by default.');self.scl_button.toggled.connect(self.scl_changed);mask_row.addWidget(self.scl_button);self.scl_button.hide();p.addLayout(mask_row)
        self.sensor.currentTextChanged.connect(self.scl_sensor_state)
        self.button(p,'Review / exclude monthly Medians',self.review_previews)
        self.complete_spectral_button=self.button(p,'Complete all-band Medians locally',self.complete_spectral);self.complete_spectral_button.hide()
        self.add_button=self.button(p,'Add monthly composite…',self.add_monthly_composite)
        small=QLabel('* Scene-wide cloud metadata, not ROI cloud cover or bathymetric accuracy. Unknown metadata stays Unknown.\nCopernicus account access is not connected in this alpha.');small.setWordWrap(True);p.addWidget(small);p.addStretch()
        p=self.page('ICESat-2 ATL24 via SlideRule atl24x. NSIDC documents V002 coverage: 2018-10-14 to 2024-11-07 (checked 2026-11-09). SlideRule served release/latest date and newer-release coverage: not verified. Request dates do not guarantee available data.',scrollable=True)
        self.build_reference_controls(p);query_start=p.count()
        self.build_sr_github_auth_card(p)
        self.start=QDateEdit();self.start.setCalendarPopup(True);self.start.setDisplayFormat('yyyy-MM-dd');self.start.setDate(dt.date(2018,10,14));p.addWidget(QLabel('Start date'));p.addWidget(self.start)
        self.end=QDateEdit();self.end.setCalendarPopup(True);self.end.setDisplayFormat('yyyy-MM-dd');self.end.setDate(dt.date.today());p.addWidget(QLabel('End date'));p.addWidget(self.end)
        p.addWidget(QLabel('Choose confidence before downloading. Adjust and download again as needed, then Accept the result you want to use. Points appear above imagery.'))
        self.filter_on=QCheckBox();self.filter_on.setChecked(True)  # compatibility state; query always uses a minimum
        self.threshold=QDoubleSpinBox(self);self.threshold.setRange(0,1);self.threshold.setSingleStep(.01);self.threshold.setDecimals(17);self.threshold.setValue(.90);self.threshold.hide()
        self.download_threshold=QDoubleSpinBox();self.download_threshold.setRange(0,1);self.download_threshold.setSingleStep(.01);self.download_threshold.setDecimals(2);self.download_threshold.setValue(.90);p.addWidget(QLabel('Download minimum confidence (≥)'));p.addWidget(self.download_threshold)
        self.ice_button=self.button(p,'Download ATL24 points',self.icesat)
        self._ice_controls=[p.itemAt(0).widget()]+[p.itemAt(i).widget() for i in range(query_start,p.count()) if p.itemAt(i).widget()]
        self.ice_status=QLabel('Choose confidence, then Download. No result accepted.');self.ice_status.setWordWrap(True);p.addWidget(self.ice_status)
        self.accept_points_button=self.button(p,'Accept points',self.save_points);self.accept_points_button.setEnabled(False)
        self.accept_points_button.setStyleSheet('QPushButton {background:#176fc0;color:white;font-weight:600} QPushButton:disabled {background:#e3e8ef;color:#8894a5}')
        self.build_point_filter(p)
        self.reference_quality=self.button(p,'Quality plots',self.review_quality)
        p.addWidget(QLabel('Every request is preserved separately. Geographic and UTM coordinates are retained; heights keep their source vertical reference.'));p.addStretch()
        self.date_window_toolbar=QFrame();self.date_window_toolbar.setStyleSheet('QFrame {background:#ffffff;border:1px solid #d5dfeb;border-radius:4px}')
        date_layout=QVBoxLayout(self.date_window_toolbar);date_layout.setContentsMargins(10,4,10,4);date_layout.setSpacing(0)
        date_header=QHBoxLayout();date_header.addWidget(QLabel('Point date filter'));self.date_window_label=QLabel();date_header.addStretch();date_header.addWidget(self.date_window_label);date_layout.addLayout(date_header)
        self._date_filter_source=None;self._date_filter_range=None
        self.date_window=DateWindowSlider(0,0,0,0);self.date_window.setEnabled(False);self.date_window.setAccessibleName('Loaded point date filter');self.date_window.setToolTip('Filter downloaded points by UTC date. Download Start/End calendars are separate. Drag either handle; Left/Right moves one day.');date_layout.addWidget(self.date_window)
        self.center_layout.insertWidget(0,self.date_window_toolbar);self.date_window_toolbar.hide()
        self.date_window.valuesChanged.connect(self.date_window_changed);self.sync_date_window()
        self.confidence_toolbar=QFrame();self.confidence_toolbar.setStyleSheet('QFrame {background:#ffffff;border:1px solid #d5dfeb;border-radius:4px}');bar=QHBoxLayout(self.confidence_toolbar)
        self.confidence_label=QLabel('Confidence · no loaded points');bar.addWidget(self.confidence_label)
        self.confidence_slider=QSlider(Qt.Horizontal);self.confidence_slider.setRange(0,1000);self.confidence_slider.setValue(0);self.confidence_slider.setEnabled(False);self.confidence_slider.setTracking(False);bar.addWidget(self.confidence_slider,1)
        self.point_count=QLabel('Displayed: 0 / 0');bar.addWidget(self.point_count)
        self.bottom_layout.insertWidget(0,self.confidence_toolbar);self.confidence_toolbar.hide()
        self.confidence_slider.valueChanged.connect(self.confidence_slider_changed)
        self.threshold.valueChanged.connect(self.filter_points);self.download_threshold.valueChanged.connect(self.invalidate_point_acceptance);self.start.dateChanged.connect(lambda date:self.calendar_window_changed('start'));self.end.dateChanged.connect(lambda date:self.calendar_window_changed('end'))
        p=self.page('Optional Water Masking and OSW. Review and accept each independently. Processing uses the intersection of study area and enabled accepted polygons.',scrollable=True)
        self.build_water_controls(p)
        self.osw_enabled=QCheckBox('Use OSW · optional');p.addWidget(self.osw_enabled)
        self.osw_content=QFrame();p.addWidget(self.osw_content);p=QVBoxLayout(self.osw_content);p.setContentsMargins(0,0,0,0)
        self.osw_enabled.toggled.connect(self.mask_options_changed);self.osw_content.setEnabled(False)
        from ...core.studio_adapters.engine import METHODS
        self.osw_method=QComboBox();self.osw_method.addItem('Choose an OSW method…',None)
        for method in METHODS:self.osw_method.addItem(method['label'],method['id'])
        p.addWidget(self.osw_method)
        self.deep_controls=QFrame();deep_layout=QVBoxLayout(self.deep_controls);deep_layout.setContentsMargins(0,0,0,0)
        deep_help=QLabel('1. Choose a monthly image.\n2. Draw a polygon in a deep/dark water area; double-click to finish.\n3. Generate and review the OSW polygons. This drawing is a reference sample, not the final OSW boundary.');deep_help.setWordWrap(True);deep_layout.addWidget(deep_help)
        self.deep_image=QComboBox();self.deep_image.setMinimumHeight(36);deep_layout.addWidget(self.deep_image)
        self.button(deep_layout,'Draw Deep / Dark polygon',self.draw_deep_reference).setMinimumHeight(38)
        self.button(deep_layout,'Reset reference polygon',self.reset_deep_reference).setMinimumHeight(38)
        self.deep_status=QLabel('No Deep / Dark reference drawn.');self.deep_status.setWordWrap(True);deep_layout.addWidget(self.deep_status);p.addWidget(self.deep_controls);self.deep_controls.hide()
        self.osw_method.currentIndexChanged.connect(self.update_deep_controls)
        self.button(p,'Generate & review OSW polygons',self.generate_osw)
        self.button(p,'Import existing polygon…',self.osw)
        self.osw_review_button=self.button(p,'Review OSW polygons',self.review_osw);self.osw_review_button.hide()
        self.osw_status=QLabel('No OSW polygon accepted. Optional step.');self.osw_status.setWordWrap(True);p.addWidget(self.osw_status);p.addStretch()
        self.build_processing_page()
        self.build_correction_page()
        self.build_validation_page()
    def apply_map_label_language(self,*args):
        combo=getattr(self,'language',None)
        if combo is None:return
        map_code=LANGUAGES.get(combo.currentText(),'en')
        self.map.set_language(map_code)
    def _on_map_backend_changed(self,backend_name):
        if hasattr(self,'language'):
            can_translate=backend_name=='maplibre' or (backend_name=='qgs_canvas_osm' and bool(getattr(self.map.canvas_backend,'vector_ready',False)))
            self.language.setEnabled(True)
            self.language.setToolTip('Interface and basemap place-name language (uses local place names where translations are unavailable).' if can_translate else 'Interface language; raster basemap tile labels remain unchanged.')
    def set_workspace_callbacks(self,exit_cb=None,reset_cb=None,hosted=False):
        self._exit_studio_callback=exit_cb;self._reset_layout_callback=reset_cb
        if hasattr(self,'reset_layout_button'):self.reset_layout_button.setVisible(bool(hosted and reset_cb))
        if hasattr(self,'toggle_qgis_map_action'):self.toggle_qgis_map_action.setVisible(bool(hosted and exit_cb))
        if hasattr(self,'reset_layout_action'):self.reset_layout_action.setVisible(bool(hosted and reset_cb))
    def reattach_standalone_panels(self):
        for panel in (self.left_panel,self.center_panel,self.right_panel):
            if self.main_split.indexOf(panel)<0:self.main_split.addWidget(panel)
            panel.show()
        self.main_split.setSizes([310,820,285])
    def translate(self):
        code=LANGUAGES[self.language.currentText()];self.title.setText(STEPS['en'][self.index])
        for b,text in zip(self.step_buttons,STEPS['en']):b.setToolTip(text)
        self.apply_map_label_language()
        self.map._call('setInterfaceLabels',dict(mapScale=ui_text('Map Scale',code),drawHelp=ui_text('Click vertices \u00b7 Double-click to finish \u00b7 Right-click to cancel',code),osw=ui_text('OSW polygon',code),deep=ui_text('Deep / Dark reference',code)))
        self.processing_translate();self.correction_translate('en')
        if hasattr(self,'_info_panel'):self.info_translate('en')
        self.cancel.setText(self._pt("cancelbutton"))
        self.update_activity()
        if hasattr(self,'ui_localizer'):
            self.ui_localizer.set_code(code)
            if hasattr(self,'_ui_log_lines'):
                self.logbox.setPlainText('\n'.join(ui_text(line,code) for line in self._ui_log_lines))
                self._scroll_log_to_bottom()
    def selected_months(self):return [i+1 for i,c in enumerate(self.month_checks) if c.isChecked()]
    def gate(self,n):
        reason=self.reset_gate(n)
        if reason:return reason
        if n>=3 and self.ready_composite_mode and (not self.composites or not all(r.get('imported_composite') for r in self.composites if r.get('use',True))):return 'Add and review the ready-made monthly composites first.'
        if n>=5:
            if self.water_enabled.isChecked() and not (self.water_state or {}).get('accepted'):return 'Accept a water polygon or disable Water Masking.'
            if self.osw_enabled.isChecked() and not (self.osw_state or {}).get('accepted'):return 'Accept an OSW polygon or disable OSW.'
            if getattr(self,'_domain_error',None):return self._domain_error
        if n>=1 and not self.area:return 'Select a valid study area first.'
        if n>=2 and not self.ready_composite_mode and (not self.noaa_result or not self.noaa_result.get('complete')):return 'Fetch a complete NOAA Kd490 ranking for this ROI/year first.'
        if n>=2 and not self.ready_composite_mode and len(self.selected_months())!=int(self.count.currentText()):return 'Select exactly '+self.count.currentText()+' available ranked months first.'
        if n>=2 and not self.ready_composite_mode and any(m not in self.noaa_result['order'] for m in self.selected_months()):return 'A selected month has no valid NOAA Kd490 value.'
        if n>=3 and not self.files:return 'Download clipped ROI imagery or add monthly composites first.'
        if n>=3 and not self.reviewed:return 'Review and accept monthly composites first.'
        if n>=4 and (not self.atl or not getattr(self,'points_approved',False) or not self.ice_result_covers_review()):return 'Load and Accept the reference points for the current settings first.'
        if n>=6:
            try:
                if not self.processing_result or '5' in self._reset_stale:raise ValueError('Stage3 result required')
                self._processing_record(self.processing_result['run'])
                from .processing_ui import input_signature
                if input_signature(json.loads((self.project/'project.json').read_text(encoding='utf-8')),self.project)!=self.processing_result['input_signature']:raise ValueError('Stage3 inputs changed')
            except (OSError,ValueError,KeyError):return 'Complete Stage3 with the current accepted inputs before control-point correction.'
        return None
    def refresh_continue(self):
        if not hasattr(self,'next'):return
        self.refresh_export()
        if self.index==7:
            self.next.setText(self.export_results_button.text());self.next.setEnabled(self.export_results_button.isEnabled())
        else:self.next.setText('Continue');self.next.setEnabled(self.job is None and self.gate(self.index+1) is None)
    def go(self,n):
        if self.job:self.info('Wait for the current job, or cancel the transfer.');return
        reason=self.gate(n) if n>self.index else None
        if reason:self.info(reason);return
        if self.index==1 and n!=1:self.map.set_layer_visibility('noaa',False)
        if self.index==4 and n!=4:self.clear_osw_preview();self.map.cancel_drawing()
        self.index=n;self.pages.setCurrentIndex(n);self.scene_panel.setVisible(n==2 and not self.median_preview_visible);self.confidence_toolbar.setVisible(n==3 and not self.is_insitu());self.date_window_toolbar.setVisible(n==3 and not self.is_insitu());self.translate()
        for i,b in enumerate(self.step_buttons):b.setStyleSheet('background:#176fc0;color:white' if i==n else '')
        self.noaa_toolbar.hide();self.median_toolbar.setVisible(n==2 and self.median_preview_visible);self.osw_toolbar.hide()
        self.refresh_continue()
        if n>=3:
            self.retain_accepted_imagery();self.median_toolbar.hide();self.osw_toolbar.hide()
            if self.preview_item:
                self.preview_item=None;self.pending_preview=None;self.preview_generation+=1;self.preview_timer.stop()
                if self.preview_job:self.preview_job.cancel.set()
        if n==3:self.update_ice_state()
        if n==4:self.update_osw_state();self.update_deep_controls();self.update_water_methods();self.update_processing_domain()
        if n==6:self.refresh_correction_sources()
        if n==5:
            if not getattr(self,"_processing_osw_initialized",False):
                self.processing_osw.setChecked(self.osw_enabled.isChecked());self._processing_osw_initialized=True
            self.processing_update()

    def _jump_log_to_bottom(self):
        if not hasattr(self,'logbox') or getattr(self,'_closing',False):return
        try:
            move_op=getattr(QTextCursor,'MoveOperation',QTextCursor)
            cursor=self.logbox.textCursor()
            cursor.movePosition(move_op.End)
            self.logbox.setTextCursor(cursor)
            self.logbox.ensureCursorVisible()
            sb=self.logbox.verticalScrollBar()
            if sb is not None:sb.setValue(sb.maximum())
        except RuntimeError:pass
    def _scroll_log_to_bottom(self):
        if not hasattr(self,'logbox'):return
        self._jump_log_to_bottom()
        if hasattr(self,'_scroll_timer') and not self._scroll_timer.isActive():self._scroll_timer.start()
    def log(self,text):
        # Never persist signed URL query strings in error messages.
        text=re.sub(r'(https?://[^\s?]+)\?[^\s]+',r'\1?[redacted]',str(text))
        line=dt.datetime.now().astimezone().isoformat(timespec='seconds')+'  '+text
        if hasattr(self,'_ui_log_lines'):self._ui_log_lines.append(line)
        self.logbox.append(ui_text(line))
        self._scroll_log_to_bottom()
        with (self.project/'process.log').open('a',encoding='utf-8') as f:f.write(line+'\n')
    def info(self,text):QMessageBox.information(self,'Bathymetrix-AI Studio',ui_text(str(text)))
    def accept_geometry(self,geometry):
        if self.job:self.info('Finish the active job before changing the study area.');return
        try:self.accept_area(area_from_geometry(geometry))
        except Exception as e:self.info(e)
    def accept_area(self,area):
        if self.job:self.info('Finish the active job before changing the study area.');return
        if area.warnings:
            answer=QMessageBox.question(self,'Projection review','\n'.join(area.warnings)+'\nUse this UTM zone for this project?',QMessageBox.Yes|QMessageBox.No)
            if answer!=QMessageBox.Yes:return
        self.clear_reset_stale(0);self.deep_reference=None;self.map.set_deep_reference(None);self.area=area;self.invalidate_noaa();self.map.set_area(area.wgs84)
        self.crs.setText(f'Processing CRS: EPSG:{area.epsg}\nOriginal files keep their source CRS.');self.map_status.setText(self.crs.text())
        self.log(f'ROI selected. Processing CRS EPSG:{area.epsg}; basemap stays EPSG:3857.');self.save_project(silent=True)
    def reset_polygon(self):
        if self.job:self.info('Finish the active job before resetting the study area.');return
        self.deep_reference=None;self.area=None;self.invalidate_noaa();self.map.reset_area()
        self.crs.setText('Processing CRS: not selected');self.map_status.setText('Draw or import a study area. Map Scale is shown on the map.')
        self.go(0);self.save_project(silent=True);self.log('Study polygon reset. Dependent reviews cleared; saved files retained.')
    def import_area(self):
        path,_=QFileDialog.getOpenFileName(self,'Study boundary',str(self.project),'Shapefile (*.shp);;GeoJSON (*.geojson *.json);;All vector files (*)')
        if path:
            try:self.accept_area(load_area(path))
            except Exception as e:self.info(e)
    def invalidate_imagery(self,*args):
        self.invalidate_water()
        self.invalidate_osw();self.items=[];self.files=[];self.atl=None;self.points_approved=False;self.composites=[];self._mask_only_review=False;self.reviewed=False;self.local_registered=False
        if hasattr(self,'scene_panel'):self.scene_panel.set_items([],self.selected_months() if hasattr(self,'month_checks') else [])
        if hasattr(self,'preview_timer'):self.clear_scene_preview()
        if hasattr(self,'map'):self.map.set_points([])
        self._atl_query_signature=None
        if hasattr(self,'point_count'):self.point_count.setText('Displayed: 0 / 0')
        self.update_ice_state()
    def invalidate_noaa(self,*args):
        self.noaa_result=None;self.invalidate_imagery();self.update_noaa_grid()
        if hasattr(self,'noaa_status'):
            self.noaa_status.setText('NOAA ranking needs refresh for the selected ROI/year.')
            for i,c in enumerate(self.month_checks):
                c.blockSignals(True);c.setChecked(False);c.setText(str(i+1)+' · '+calendar.month_abbr[i+1]);c.setEnabled(False);c.setStyleSheet('');c.blockSignals(False)
    def rank_water(self):
        if not self.area:self.info('Select a study area first.');return
        from ...core.studio_adapters.runtime_paths import water_clarity_dir
        area=self.area;year=int(self.year.currentText());folder=water_clarity_dir(self.project)
        self.run_job(lambda log,cancel:fetch_ranking(area,year,folder,log,cancel),self.show_ranking)
    def focus_noaa_month(self,month):
        index=self.noaa_grid_month.findData(month)
        if index>=0:
            if self.noaa_grid_month.currentIndex()==index:self.show_noaa_cells()
            else:self.noaa_grid_month.setCurrentIndex(index)
    def noaa_cell_menu(self,month,widget,pos):
        menu=QMenu(widget);action=menu.addAction('View NOAA cells · '+calendar.month_name[month])
        if menu.exec(widget.mapToGlobal(pos))==action:self.focus_noaa_month(month)
    def show_noaa_cells(self,*args):
        from ...core.studio_adapters.noaa import contributing_features
        month=self.noaa_grid_month.currentData()
        features=contributing_features(self.noaa_result,month) if month else []
        self.map.set_noaa(features,month)
        if hasattr(self,'noaa_grid_status'):self.noaa_grid_status.setText(str(len(features))+' contributing NOAA cells · click a cell for Kd490.' if features else ('Older ranking has no cell footprints. Fetch NOAA to add them.' if self.noaa_result and month else 'Fetch NOAA to display contributing grid cells.'))
    def update_noaa_grid(self):
        if not hasattr(self,"noaa_grid_month"):return
        previous=self.noaa_grid_month.currentData();self.noaa_grid_month.blockSignals(True);self.noaa_grid_month.clear()
        for record in sorted((self.noaa_result or {}).get("months",[]),key=lambda v:v["month"]):
            if record.get("kd_mean") is not None:self.noaa_grid_month.addItem(str(record["month"])+" · "+calendar.month_name[record["month"]],record["month"])
        target=previous or next(iter((self.noaa_result or {}).get("order",[])),None);index=self.noaa_grid_month.findData(target);self.noaa_grid_month.setCurrentIndex(max(0,index));self.noaa_grid_month.blockSignals(False);self.show_noaa_cells()
    def show_ranking(self,result):
        self.noaa_result=result
        if result.get("complete"):self.clear_reset_stale(1)
        self.noaa_status.setText(f"VIIRS / Suomi-NPP · ~4 km · m⁻¹\nSource latest: {result['latest_available_timestamp'][:10]}\nValid months: {len(result['order'])} / 12"+(' · INCOMPLETE: retry failed requests' if not result['complete'] else ''))
        self.noaa_status.setToolTip(json.dumps({k:v for k,v in result.items() if k!="months"},indent=2));self.recommend_months();self.update_noaa_grid()
    def recommend_months(self,*args):
        self.invalidate_imagery()
        if not self.noaa_result:return
        n=int(self.count.currentText());order=self.noaa_result['order'];recommended=set(order[:n]) if self.noaa_result.get('complete') else set()
        for month,c in enumerate(self.month_checks,1):
            c.blockSignals(True);c.setChecked(month in recommended);c.blockSignals(False)
        self.render_month_calendar()
        if len(order)<n:self.log(f'Only {len(order)} months have valid NOAA Kd490. Cannot recommend {n}; select a smaller count if available.')
        self.update_month_calendar()
        self.log('NOAA product: VIIRS / Suomi-NPP, ~4 km. Ranking uses area-weighted valid ROI values, ascending. Coverage remains visible.')
    def render_month_calendar(self):
        records={record['month']:record for record in (self.noaa_result or {}).get('months',[])}
        for month,check in enumerate(self.month_checks,1):
            record=records.get(month,{})
            value=record.get('kd_mean');available=value is not None
            check.setEnabled(available)
            label=str(month)+' · '+calendar.month_abbr[month]
            if available:
                label+=f" #{record.get('rank','?')}\n{value:.4f}\n{record.get('coverage_percent',0):.0f}%"
            elif self.noaa_result:label+='\nNo data'
            check.setText(label);check.setToolTip(json.dumps({k:v for k,v in record.items() if k!="contributing_cells"},indent=2) if record else '')
        self.update_month_calendar()
    def update_month_calendar(self):
        if not hasattr(self,'month_checks'):return
        selected=len(self.selected_months());required=int(self.count.currentText())
        if hasattr(self,'month_selection_status'):self.month_selection_status.setText(f'Selected: {selected} / {required} · change any available month')
        for check in self.month_checks:check.setStyleSheet('background:#dceafb;border-radius:4px' if check.isChecked() else '')
        self.refresh_continue()
    def month_selection_changed(self,*args):self.invalidate_imagery();self.update_month_calendar()
    def use_ready_composites(self):
        if not self.area:self.info('Select a study area first.');return
        self.ready_composite_mode=True;self.go(2);self.add_monthly_composite()
    def add_monthly_composite(self):
        if self.job:return
        if not self.area:self.info('Select a study area first.');return
        from .import_dialog import CompositeDialog
        dialog=CompositeDialog(self.year.currentText(),self)
        if dialog.exec()!=QDialog.Accepted:return
        specification=dialog.specification()
        if self.composites and any(r.get('year',int(self.year.currentText()))!=specification['year'] for r in self.composites):self.info('Use one study year per project. Create a new project for another year.');return
        if self.composites and any(r.get('month')==specification['month'] for r in self.composites):self.info('This month is already present;use a new project to compare a replacement without overwriting it.');return
        self._pending_composite_import=specification;self.start_composite_import()
    def start_composite_import(self):
        from ...core.studio_adapters.monthly_import import import_month
        specification=self._pending_composite_import
        target='Sentinel-2' if specification['sensor']=='Sentinel' else 'Landsat (local composites)'
        if self.composites and self.sensor.currentText()!=target:self.info('Use one sensor family per project.');return
        if target not in [self.sensor.itemText(i) for i in range(self.sensor.count())]:self.sensor.addItem(target)
        self.year.setCurrentText(str(specification['year']));self.sensor.setCurrentText(target)
        self.ready_composite_mode=True;project=self.project;area=self.area
        def ready(record):
            self.invalidate_water();self.invalidate_osw();self.composites.append(record);self.files.extend(v['path'] for v in record['spectral']['bands'].values());self.reviewed=False;self.local_registered=True;self.update_water_methods()
            months={r['month'] for r in self.composites}
            for i,check in enumerate(self.month_checks):check.blockSignals(True);check.setChecked(i+1 in months);check.blockSignals(False)
            self.update_month_calendar();self.update_water_methods();self.save_project(silent=True);self.review_previews()
        from ...core.studio_adapters.runtime_paths import imagery_imported_dir
        self.run_job(lambda log,cancel:import_month(specification['paths'],sensor=specification['sensor'],year=specification['year'],month=specification['month'],encoding=specification['encoding'],area=area,output=imagery_imported_dir(project),log=log,cancelled=cancel),ready,operation='start_composite_import')
    def scene_selection_changed(self):
        self.invalidate_osw()
        self.files=[];self.composites=[];self._mask_only_review=False;self.reviewed=False;self.atl=None;self.points_approved=False;self.local_registered=False;self.map.set_points([])
        self.save_project(silent=True)
    def cloud_changed(self,value):
        if self.preview_item and (cloud_percent(self.preview_item) is None or cloud_percent(self.preview_item)>value):self.clear_scene_preview()
        self.log(f'Scene cloud filter: <= {value}%. ROI footprint must exceed 95%.')
    def approved_scene_ids(self):
        return {row['id'] for record in self.composites if record.get('use',True) for row in record.get('lineage',[])} if self.reviewed else set()
    def clear_scene_preview(self):
        self.clear_osw_preview()
        self.preview_generation+=1;self.preview_item=None;self.pending_preview=None;self.preview_suspended=False;self.last_preview_key=None;self._preview_error=False
        if hasattr(self,'preview_timer'):self.preview_timer.stop()
        if self.preview_job:self.preview_job.cancel.set()
        self.median_preview_result=None;self.median_preview_visible=False
        if hasattr(self,"median_toolbar"):self.median_toolbar.hide()
        if not (self.index>=3 and self.map.active_raster and self.map.layers.get(self.map.active_raster,{}).get('accepted_median')):self.map.clear_overlay()
        self.scene_panel.set_preview(None);self.scene_panel.setVisible(self.index==2);self.update_activity()
        if hasattr(self,'map_status') and hasattr(self,'crs'):self.map_status.setText(self.crs.text())
    def preview_scene(self,item):
        if not self.area:return
        if self.preview_item and scene_key(self.preview_item)==scene_key(item) and not self.preview_suspended:
            self.clear_scene_preview();return
        self.clear_scene_preview();self.preview_item=item;self.scene_panel.set_preview(item);self.refresh_preview()
    def schedule_scene_preview(self):
        if (self.preview_item or self.median_preview_visible) and not self._closing and not self.preview_suspended:self.preview_timer.start(350)
    def preview_median(self,record):
        if not record or not self.area:return
        if self.job:self.info('Finish the current task before opening a Median preview.');return
        if not any(r.get('path')==record.get('path') for r in self.composites):self.info('This Median review is out of date. Open the current review.');return
        if self.reviewed and record.get('use',True):self.show_accepted_median(record);return
        same=self.median_preview_result and self.median_preview_result.get('path')==record.get('path')
        visible=not (same and self.median_preview_visible)
        self.clear_scene_preview();self.median_preview_result=record;self.median_preview_visible=visible
        from .median_display import title
        from .median_review import uses_scl
        self.set_scl_state(uses_scl(record))
        self.median_label.setText('Monthly Median · '+title(record)+' · SCL '+('On' if uses_scl(record) else 'Off'));self.median_toggle.setChecked(visible);self.median_toolbar.setVisible(self.index==2);self.scene_panel.setVisible(self.index==2 and not visible)
        if visible:
            def after_layout():
                if self._closing or not self.median_preview_visible or not self.median_preview_result or self.median_preview_result.get('path')!=record.get('path'):return
                if self.map.roi:self.map.fit(self.map.roi)
                self.refresh_preview()
            QTimer.singleShot(0,after_layout)
    def refresh_preview(self):
        if (not self.preview_item and not self.median_preview_visible) or not self.area or self._closing or self.preview_suspended:return
        from shapely.geometry import shape
        from shapely.ops import transform
        from pyproj import Transformer
        if self.median_preview_visible:
            record=self.median_preview_result;kind='median';viewport=self.map.viewport_mercator();size=(self.map.width(),self.map.height());key=(kind,record['path'],tuple(round(v,2) for v in viewport),size)
        else:
            from ...core.studio_adapters.domain import _reproject_geom
            record=self.preview_item;kind='scene';viewport=_reproject_geom(shape(self.area.wgs84),4326,3857).bounds;size=(1200,1200);key=(scene_key(record),json.dumps(self.area.wgs84,sort_keys=True),str(self.project),self.scl_button.isChecked())
        if key==self.last_preview_key:return
        self.last_preview_key=key;self.preview_generation+=1;generation=self.preview_generation
        self.pending_preview=(kind,record,self.area,viewport,size,generation,self.scl_button.isChecked())
        if self.preview_job:self.preview_job.cancel.set()
        else:self.start_scene_preview()
    def start_scene_preview(self):
        if not self.pending_preview or self._closing:return
        kind,item,area,viewport,size,generation,scl_mask=self.pending_preview;self.pending_preview=None
        from .preview_cache import render_cached_scene
        from ...core.studio_adapters.runtime_paths import cache_root
        cache_dir=cache_root()/"scene_rgb"
        from ...core.studio_adapters.preview_process import render_median
        job=Job(lambda log,cancel:render_cached_scene(item,area,viewport,size,cache_dir,log,cancel,scl_mask=scl_mask,originals=area_folder(self.project,area)) if kind=="scene" else render_median(item,area,viewport,size,log,cancel));self.save_project(silent=True)
        from .pause_ui import fingerprint
        job.pause_supported=True;job.resume_spec={'action':'preview_scene' if kind=='scene' else 'preview_median','item':item['id'] if kind=='scene' else item['path'],'project':str(self.project),'fingerprint':fingerprint(self.project/'project.json')};job.signals.paused.connect(lambda:self.record_pause(job))
        self.bind_job_timing(job,"scene_preview" if kind=="scene" else "median_preview");self.preview_job=job;self._preview_error=False;self.update_activity()
        job.signals.log.connect(self.log)
        job.signals.progress.connect(lambda data:self.receive_progress(job,data))
        def ready(result):
            if generation!=self.preview_generation or self._closing:return
            if result.get('empty'):
                self.map.clear_overlay();self.scene_panel.set_preview(None)
                if result.get('coverage_rejected'):
                    if result.get('preview_valid_percent') is not None:item['_preview_valid_percent']=result['preview_valid_percent']
                    self.scene_panel.render();self.scene_selection_changed()
                    self.map_status.setText('Scene excluded: insufficient ROI coverage. Required: more than 95%.')
                    self.log('Scene excluded by ROI coverage rule; cloud percentage is separate.')
                else:self.map_status.setText('No valid '+('Median' if kind=='median' else 'scene')+' RGB pixels in the current map view.')
                return
            if self.index>=3:
                if kind=='scene':return
                if kind=='median' and not any(r.get('use',True) and r['path']==item['path'] for r in self.composites):return
            image=QImage(result['rgba'],result['width'],result['height'],result['width']*4,QImage.Format_RGBA8888).copy()
            note=('Monthly Median RGB' if kind=='median' else 'Scene RGB')+' · '+str(result.get('acquired','Unknown date'))+' · SCL '+('On' if (result.get('scl_mask_enabled') if kind=='scene' else item.get('settings',{}).get('scl_enabled',bool(item.get('settings',{}).get('scl_excluded')))) else 'Off')+' · Display only'
            if kind=='median' and self.reviewed and item.get('use',True):
                from .median_display import title
                note='Monthly Median · '+title(dict(item,year=item.get('year') or int(self.year.currentText())))
            elif kind=='scene' and self.reviewed and item['id'] in self.approved_scene_ids():note='Scene · '+str(result.get('acquired','Unknown date'))
            self.map.set_overlay(image,result['bounds'],note,layer_id=('scene:'+item['id']) if kind=='scene' else ('median:'+item['path']))
            metadata={k:v for k,v in result.items() if k!='rgba'};self.map.setToolTip('')
            if self.map.active_raster in self.map.layers:self.map.layers[self.map.active_raster]['preview_metadata']=metadata
            self.map_status.setText(f"{result['id']} · {result['source']} · "+('Local saved Median · source values unchanged' if kind=='median' else product_label(item)))
            self.log('Monthly Median ready on map · local file only' if kind=='median' else 'Scene RGB ready · '+('Cache hit' if result.get('cache_hit') else 'Cached'))
        def failed(error):
            if generation==self.preview_generation and not self._closing:
                self.preview_suspended=True;self.pending_preview=None;self.preview_timer.stop();self._preview_error=True;self.scene_panel.set_preview(None)
                self.log('Scene preview failed: '+error)
                self.map_status.setText('Preview paused after error. Select the scene to retry after the indicated wait; automatic retries stopped.')
        def done():
            self.preview_job=None
            if self.pending_preview and not self._closing:self.start_scene_preview()
            self.update_activity()
        job.signals.result.connect(ready);job.signals.error.connect(failed);job.signals.finished.connect(done)
        QThreadPool.globalInstance().start(job)
    def _on_exec_snapshot_worker(self,state,activity,info):
        try:
            snap=self._exec_controller.snapshot()
            msg=(info or {}).get('message') or activity or snap.message or state.value
            snap.message=msg
            self._exec_snapshot_signal.emit(snap)
        except RuntimeError:pass
    def _on_exec_snapshot_gui(self,snap):
        if getattr(self,'_closing',False):return
        self._last_exec_snapshot=snap
        self.update_activity()
        self.update_elapsed()
    def receive_progress(self,job,data):
        if job is not self.job and job is not self.preview_job:return
        job.progress_state=data
        if job is self.job and hasattr(self,'_exec_controller'):
            stage=str(data.get('label') or data.get('phase') or '')
            if stage:self._exec_controller.set_stage(stage,stage)
        now=time.monotonic();pct=data.get('percent')
        if pct is None or pct>=99.5 or (now-getattr(self,'_last_progress_ui_ts',0.0))>=0.1:
            self._last_progress_ui_ts=now
            self.update_activity()
            if data.get("stage3"):self.processing_phase.setText(data.get("label",""))
    def update_activity(self):
        self.refresh_continue()
        if not hasattr(self,'status'):return
        from ...core.execution_control import ExecutionState
        ctrl=getattr(self,'_exec_controller',None)
        cstate=ctrl.state if ctrl is not None else ExecutionState.IDLE
        snap=ctrl.snapshot() if ctrl is not None else None
        busy=self.job is not None or self.preview_job is not None
        if cstate==ExecutionState.PAUSED:
            text='Paused';foreground='#92400e';background='#fef9c3'
        elif cstate==ExecutionState.PAUSE_REQUESTED:
            text='Pausing...';foreground='#92400e';background='#fef3c7'
        elif cstate==ExecutionState.CANCELLATION_REQUESTED:
            text='Cancelling...';foreground='#991b1b';background='#fee2e2'
        elif busy:
            text='Working';foreground='#1d4ed8';background='#dbeafe'
        elif cstate==ExecutionState.CANCELLED:
            text='Cancelled';foreground='#991b1b';background='#fee2e2'
        elif self._job_error or self._preview_error or cstate==ExecutionState.FAILED:
            text='Error';foreground='#991b1b';background='#fee2e2'
        elif cstate==ExecutionState.COMPLETED:
            text='Completed';foreground='#065f46';background='#d1fae5'
        else:
            text='Ready';foreground='#166534';background='#dcfce7'
        current=self.job if self.job is not None else self.preview_job
        state=getattr(current,'progress_state',{}) or {};percent=state.get('percent')
        if busy and percent is not None and cstate!=ExecutionState.PAUSED:text+=f" · {percent:.0f}%"
        self.status.setText(text);self.status.setToolTip(state.get('label','Waiting for measurable progress') if busy else '')
        self.progress_bar.setVisible(busy)
        if busy:
            self.progress_bar.setRange(0,0 if percent is None else 100)
            if percent is not None:self.progress_bar.setValue(round(percent))
            self.progress_bar.setToolTip(state.get('label','Waiting for service response'))
        if hasattr(self,'mon_operation_label'):
            op_name=getattr(self,'_active_operation_label','Idle') if self.job is not None else (getattr(self,'_last_operation_label','Idle') if cstate in (ExecutionState.COMPLETED,ExecutionState.CANCELLED,ExecutionState.FAILED,ExecutionState.PAUSED) else 'Idle')
            full_op=f"{op_name} ({text})"
            self.mon_operation_label.setToolTip(full_op)
            op_w=max(90,self.mon_operation_label.width() or 140)
            self.mon_operation_label.setText(self.mon_operation_label.fontMetrics().elidedText(full_op,Qt.ElideRight,op_w))
        if hasattr(self,'mon_stage_label') and snap is not None:
            stg=snap.stage or (state.get('label') if busy else '') or '—'
            unit=snap.last_checkpoint_unit or '—'
            full_stg=f"Stage: {stg} · Unit: {unit}"
            self.mon_stage_label.setToolTip(full_stg)
            stg_w=max(140,self.monitor_card.width()-16 if hasattr(self,'monitor_card') else 220)
            self.mon_stage_label.setText(self.mon_stage_label.fontMetrics().elidedText(full_stg,Qt.ElideMiddle,stg_w))
        self.update_pause_button()
        colors=(foreground,background)
        if getattr(self,'_last_status_colors',None)!=colors:
            self._last_status_colors=colors
            self.status.setStyleSheet(f'font-weight:700;padding:5px 8px;border-radius:5px;color:{foreground};background:{background}')
    def bind_job_timing(self,job,operation):
        project=self.project;step=self.index
        def record(event):
            job.timing_recorded=True;self.record_job_timing(event,project,step,operation)
        job.signals.timing.connect(record)
    def record_job_timing(self,event,project,step,operation):
        from ...core.studio_adapters.timing import record_operation,duration_text
        try:
            ledger=record_operation(project,event,step=step+1,operation=operation)
            total=ledger['totals'];step_total=total['steps'][str(step+1)]
            self.log(f"Finished process · step {step+1} · {operation} · {event['status']} · "+duration_text(event['duration_seconds'])+' · step cumulative '+duration_text(step_total))
            if operation=='sdb_processing' and event['status']=='completed':
                self.log('SDB finished · recorded project work including downloads '+duration_text(total['work_seconds'])+' · active elapsed '+duration_text(total['active_wall_seconds'])+' · earlier unrecorded work is not included.')
        except (OSError,ValueError,KeyError) as error:self.log('Timing record unavailable: '+str(error))
        self.update_elapsed()
    def update_elapsed(self):
        from ...core.studio_adapters.timing import read_ledger,totals,duration_text
        if not hasattr(self,'elapsed_label'):return
        ledger_file=self.project/'process-timings.json'
        try:mtime=ledger_file.stat().st_mtime_ns
        except OSError:mtime=None
        cached=getattr(self,'_cached_ledger',None)
        if cached and cached[0]==str(self.project) and cached[1]==mtime:total=cached[2]
        else:
            try:total=totals(read_ledger(self.project))
            except (OSError,ValueError,KeyError):total={'work_seconds':0,'steps':{}}
            self._cached_ledger=(str(self.project),mtime,total)
        snap=self._exec_controller.snapshot() if hasattr(self,'_exec_controller') else None
        running=[job for job in (self.job,self.preview_job) if job is not None]
        if not running and snap is None and cached and cached[0]==str(self.project) and cached[1]==mtime and getattr(self,'_last_idle_elapsed_rendered',None)==(str(self.project),mtime):
            return
        elapsed=snap.total_seconds if (snap and self.job is not None) else max((time.perf_counter()-job.started_perf for job in running if hasattr(job,'started_perf')),default=0)
        active_s=snap.active_seconds if (snap and self.job is not None) else sum(time.perf_counter()-job.started_perf for job in running if hasattr(job,'started_perf') and not getattr(job,'timing_recorded',False))
        paused_s=snap.paused_seconds if snap else 0.0
        self.elapsed_label.setText(duration_text(elapsed)+' / Σ '+duration_text(total['work_seconds']+active_s))
        if hasattr(self,'mon_timing_detail'):
            self.mon_timing_detail.setText(f"Active: {duration_text(active_s)} · Paused: {duration_text(paused_s)} · Total: {duration_text(elapsed)}")
        self.elapsed_label.setToolTip('Current operation / cumulative measured work including downloads; overlapping operations add work time. Steps: '+json.dumps(total['steps']))
        if not running and (snap is None or snap.state.value in ('idle','completed','cancelled','failed')):
            self._last_idle_elapsed_rendered=(str(self.project),mtime)
        else:
            self._last_idle_elapsed_rendered=None

    def operation_failed(self,error):
        self._job_error=True;self.log('Failed: '+error);self.info(error)
    def run_job(self,fn,result,ice=False,on_error=None,operation=None):
        if self._reset_in_progress or self._reset_fault:return
        if self.job:return
        operation=operation or inspect.currentframe().f_back.f_code.co_name
        self._active_operation_label=operation;self._last_operation_label=operation
        self.save_project(silent=True)
        job=Job(fn);job.operation=operation;self.configure_pause(job,operation);self.bind_job_timing(job,operation);self.job=job;self._job_error=False;job.signals.log.connect(self.log);job.signals.result.connect(result)
        if hasattr(self,'_exec_controller'):
            job.controller=self._exec_controller
            self._exec_controller.start(activity=f'Studio · {operation}',restore_if_matching=False)
        job.signals.progress.connect(lambda data:self.receive_progress(job,data))
        if on_error:job.signals.error.connect(on_error)
        job.signals.error.connect(self.operation_failed)
        job.signals.finished.connect(lambda j=job:self.finished(j));self.cancel.setEnabled(True);self.update_activity()
        self.pages.setEnabled(False);self.median_scl_button.setEnabled(False);self.confidence_toolbar.setEnabled(False);self.date_window_toolbar.setEnabled(False);self.scene_panel.setEnabled(False);QThreadPool.globalInstance().start(job)
    def finished(self,finished_job=None):
        job=finished_job or self.job
        outcome=getattr(job,'outcome','completed') if job is not None else 'completed'
        err_msg=getattr(job,'error_message','') if job is not None else ''
        self.job=None;self.pages.setEnabled(True);self.median_scl_button.setEnabled(True);self.confidence_toolbar.setEnabled(True);self.date_window_toolbar.setEnabled(True);self.scene_panel.setEnabled(True);self.cancel.setEnabled(False)
        if hasattr(self,'_exec_controller'):
            from ...core.execution_control import ExecutionState
            if outcome=='cancelled' or self._exec_controller.is_cancel_requested():
                if self._exec_controller.state!=ExecutionState.CANCELLED:
                    self._exec_controller.mark_cancelled('Cancelled by user.')
            elif outcome=='paused':
                if self._exec_controller.state not in (ExecutionState.PAUSED,ExecutionState.INTERRUPTED):
                    self._exec_controller.mark_interrupted('Paused at safe checkpoint.')
            elif outcome=='failed' or self._job_error:
                if self._exec_controller.state!=ExecutionState.FAILED:
                    self._exec_controller.mark_failed(err_msg or 'Operation failed.')
            elif self._exec_controller.state in (ExecutionState.RUNNING,ExecutionState.PAUSE_REQUESTED,ExecutionState.RESUMING):
                self._exec_controller.mark_completed('Studio task finished')
        self.update_activity();self.update_ice_state();self.refresh_continue();self.analysis_guard();self.save_project(silent=True)
        self.refresh_github_auth_status()
        self.processing_run.setEnabled(getattr(self,"_processing_runtime_available",False))
        if self._pending_mask_preview:
            record=self._pending_mask_preview;self._pending_mask_preview=None;self.preview_median(record)
    def cancel_job(self):
        if hasattr(self,'_exec_controller'):self._exec_controller.request_cancel()
        if self.job:self.job.cancel.set();self.cancel.setEnabled(False);self.status.setToolTip('Cancelling the current task…');self.update_activity()
    def search(self):
        if self.sensor.currentText()=='Landsat (local composites)':self.info('Use Add imagery for local composites. Choose Landsat 8 or Landsat 9 to search source scenes.');return
        if self.gate(2):self.info(self.gate(2));return
        area=self.area;year=int(self.year.currentText());months=self.selected_months();sensor=self.sensor.currentText();provider=self.provider.currentText();fallback=self.fallback.isChecked()
        if provider=='Element84' and sensor!='Sentinel-2':self.info('This Element84 connector supports Sentinel-2 only. Choose MPC for Landsat.');return
        def work(log,cancel):
            try:return providers.search_imagery(area,year,months,sensor,provider,log,cancel)
            except (providers.requests.RequestException,ValueError) as e:
                if cancel() or not(fallback and provider=='Microsoft Planetary Computer' and sensor=='Sentinel-2'):raise
                log('MPC search failed; trying Element84. Source will be recorded explicitly.')
                return providers.search_imagery(area,year,months,sensor,'Element84',log,cancel)
        self.run_job(work,self.show_scenes)
    def show_scenes(self,items,state=None):
        items=deduplicate(items,self.log);self.items=annotate(items,self.area.wgs84) if self.area else items;self.scene_panel.set_items(self.items,self.selected_months(),state)
        self.log(f'{len(items)} source scenes grouped into month sheets. Cloud <= {self.scene_panel.model.cloud_max}%. Select All applies to the visible rows of its month only.')
    def download(self):
        selected=self.scene_panel.model.active_selected()
        if not selected:self.info('Select source scenes in the month sheets first.');return
        count=sum(len(providers.band_assets(i,'ALL')) for i in selected)
        answer=QMessageBox.Yes if self._resuming else QMessageBox.question(self,'Download clipped Float32 bands',f'{len(selected)} selected scenes · all available COG bands and source metadata.\nRead only study-polygon windows; no full-scene image download.\nFloat32 physical SR; QA codes preserved; native band resolution.\nOutside the study polygon is NoData. Verified 512×512 patches are reused on retry.\nStorage: {area_folder(self.project,self.area)}\nStart download?',QMessageBox.Yes|QMessageBox.No)
        if answer!=QMessageBox.Yes:return
        area=self.area;folder=area_folder(self.project,area);legacy=self.project/'originals';fallback=self.fallback.isChecked()
        self.run_job(lambda log,cancel:download_with_fallback(selected,area,folder,log,cancel,legacy,enabled=fallback),self.downloaded)
    def downloaded(self,files):
        self.invalidate_osw();self.files=files;self.reviewed=False;self.composites=[];self._mask_only_review=False;self.local_registered=False;self.atl=None;self.points_approved=False;self.map.set_points([])
        self.log(f'ROI download complete: {len(files)} clipped Float32/metadata files. Outside polygon: NoData. Monthly Medians require separate review.')
    def build_previews(self):
        selected=self.scene_panel.model.active_selected()
        if not selected:self.info('Check the source scenes to include in monthly Medians first.');return
        if self.sensor.currentText().startswith('Landsat') and self.scl_button.isChecked():self.info('SCL preview masking is available for Sentinel-2 only. Switch SCL Off for Landsat; QA_PIXEL Water is a separate optional method.');return
        missing=set(self.selected_months())-{i['_month'] for i in selected}
        message=f'{len(selected)} scenes selected. Only study-polygon COG windows will be read/reused.\nClipped Float32 SR retains native source-band resolution. Derived RGB Medians use the sensor grid (Sentinel-2: 10 m; Landsat: 30 m) in UTM.\n'+('Months without selected scenes: '+', '.join(calendar.month_abbr[m] for m in sorted(missing))+'\n' if missing else '')+'Outside polygon is NoData. Continue?'
        if not self._resuming and QMessageBox.question(self,'Build real RGB Medians',message,QMessageBox.Yes|QMessageBox.No)!=QMessageBox.Yes:return
        from ...core.studio_adapters.composites import build_months
        from ...core.studio_adapters.runtime_paths import imagery_rgb_dir,imagery_spectral_dir
        fallback=self.fallback.isChecked();scl_mask=self.scl_button.isChecked()
        def work(log,cancel):
            folder=area_folder(self.project,self.area)
            files=download_with_fallback(selected,self.area,folder,SliceLog(log,0,70),cancel,self.project/'originals',enabled=fallback)
            result=build_months(deduplicate(selected),self.area,folder,imagery_rgb_dir(self.project),SliceLog(log,70,85),cancel,scl_mask=scl_mask)
            from ...core.studio_adapters.spectral_medians import complete_months
            result=complete_months(result,selected,self.area,folder,imagery_spectral_dir(self.project),SliceLog(log,85,100),cancel)
            return files,result
        def ready(result):
            self.invalidate_osw();self.files,self.composites=result;self._mask_only_review=False;self.reviewed=False;self.local_registered=False;self.atl=None;self.points_approved=False;self.map.set_points([]);self.log('Monthly Medians ready for visual review. Review / exclude them before continuing.')
        self.run_job(work,ready)
    def review_previews(self):
        if not self.composites:
            if self.files and self.local_registered:
                if QMessageBox.question(self,'Local imagery review','No calculated monthly Medians are registered. Continue with the registered local imagery? Source lineage and dates may be unknown.',QMessageBox.Yes|QMessageBox.No)==QMessageBox.Yes:
                    self.reviewed=True;self.clear_reset_stale(2);self.log('Local imagery accepted by user; missing lineage remains unknown.');self.save_project(silent=True)
            else:self.info('Build monthly RGB Medians first.')
            return
        from .median_review import MedianReviewDialog
        signature=tuple((r.get('path'),r.get('sha256')) for r in self.composites)
        existing=self._median_review_dialog
        if existing is not None and existing.signature==signature:existing.show();existing.raise_();return
        if existing is not None:existing.close()
        dialog=MedianReviewDialog(self.composites,self);self._median_review_dialog=dialog
        dialog.previewRequested.connect(self.preview_median)
        def edited():
            self.invalidate_osw()
            self.reviewed=False;self.atl=None;self.points_approved=False;self._atl_query_signature=None;self.map.set_points([]);self.update_ice_state()
        dialog.selectionEdited.connect(edited)
        def accept(choices):
            if self.job:self.info('Finish the current task before accepting Medians.');return
            if signature!=tuple((r.get('path'),r.get('sha256')) for r in self.composites):self.info('Median list changed. Reopen review.');dialog.close();return
            if not any(choices):self.info('Retain at least one monthly Median.');return
            if [r.get('use',True) for r in self.composites]!=choices:self.invalidate_osw()
            for used,record in zip(choices,self.composites):record['use']=used
            self.reviewed=True;self.clear_reset_stale(2);self.retain_accepted_imagery()
            if not self._mask_only_review:self.atl=None;self.points_approved=False;self._atl_query_signature=None;self.map.set_points([])
            self._mask_only_review=False;self.update_ice_state()
            providers.json_atomic(self.project/'median-selection.json',self.composites);self.log(f'Median review accepted: {sum(choices)} / {len(choices)} retained. Excluded cache files are preserved.');self.save_project(silent=True);dialog.accept()
        dialog.selectionAccepted.connect(accept)
        def closed(*args):
            if self._median_review_dialog is dialog:self._median_review_dialog=None
            dialog.deleteLater()
        dialog.finished.connect(closed);dialog.show()
    def new_project(self,checked=False,*,project_folder=None):
        if self.job or self.preview_job:
            self.info('Finish the active task before creating a new project.');return
        try:
            self.save_project(silent=True)
            host=getattr(self,'_workspace_host',None) or self.parentWidget()
            if hasattr(host,'replace_studio_window'):
                try:host.replace_studio_window(self.language.currentText(),project_folder=project_folder)
                except TypeError:host.replace_studio_window(self.language.currentText())
                return
            replacement=type(self)(project_folder=project_folder)
            replacement.language.setCurrentText(self.language.currentText())
            replacement.setGeometry(self.geometry())
            if self.isMaximized():replacement.showMaximized()
            else:replacement.show()
            QApplication.instance()._bathymetrix_window=replacement
            replacement.log('New project: '+str(replacement.project))
        except Exception as error:
            self.info('Could not create a new project: '+str(error));return
        self.setAttribute(Qt.WA_DeleteOnClose,True)
        self.close()
    def new_project_in_folder(self):
        if self.job or self.preview_job:
            self.info('Finish the active task before creating a new project.');return
        from ...core.studio_adapters.runtime_paths import project_storage
        folder=QFileDialog.getExistingDirectory(self,'Select folder for the new Bathymetrix-AI project',str(project_storage()))
        if not folder:return
        self.new_project(project_folder=folder)

    def open_storage(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.project)))
    def open_folder_guide(self):
        if self.job or self.preview_job:
            self.info('Finish the active task before refreshing the folder index.');return
        from ...core.studio_adapters.runtime_paths import cache_root
        from ...core.studio_adapters.scientific_process import run_processing_isolated
        external=str(cache_root());project=self.project
        def work(log,cancel):
            return run_processing_isolated(project,ROOT,log,cancel,dict(analysis_mode='folder_index',payload=dict(external_cache=external),controller=self._exec_controller))
        def ready(result):
            if result.get('guide') and not result.get('cancelled'):
                QDesktopServices.openUrl(QUrl.fromLocalFile(result['guide']))
        self.run_job(work,ready,operation='folder_index')

    def choose_storage_location(self):
        if self.job or self.preview_job:
            self.info('Finish the active task before changing storage settings.');return
        from ...core.studio_adapters.runtime_paths import project_storage,set_storage_location
        folder=QFileDialog.getExistingDirectory(self,'Choose Bathymetrix-AI storage and cache folder',str(project_storage()))
        if not folder:return
        try:
            set_storage_location(folder)
            self.last_preview_key=None
            self.log('Cache and new-project storage: '+folder+'. Existing project files remain in '+str(self.project))
            self.info('Cache location saved and applied to future previews. New projects and downloads use the selected folder. Existing project files remain in their current location.')
        except Exception as error:self.info('Could not update storage: '+str(error))
    def set_scl_state(self,enabled):
        for button in (self.scl_button,self.median_scl_button):
            button.blockSignals(True);button.setChecked(bool(enabled));button.setText('SCL: On' if enabled else 'SCL: Off');button.blockSignals(False)
    def scl_sensor_state(self,*args):
        supported=self.sensor.currentText()=='Sentinel-2';self.scl_button.setEnabled(supported)
        if not supported:self.set_scl_state(False)
    def scl_changed(self,enabled):
        previous=not bool(enabled);self.set_scl_state(enabled)
        if self.job:self.set_scl_state(previous);return
        if self.sensor.currentText()!='Sentinel-2':self.set_scl_state(False);return
        if not self.composites:
            self.last_preview_key=None;self.refresh_preview();return
        from ...core.studio_adapters.composites import build_months,scene_path
        from ...core.studio_adapters.sr_fallback import delivery_item
        ids={source['id'] for record in self.composites for source in record.get('lineage',[])};lookup={item['id']:item for item in self.items};folder=area_folder(self.project,self.area)
        try:
            if not ids or not ids<=lookup.keys():raise ValueError('Saved source scene metadata is unavailable.')
            selected=[lookup[key] for key in sorted(ids)]
            for item in selected:
                resolved=delivery_item(folder,item);keys=['B04','B03','B02'] if 'B04' in resolved['assets'] else ['red','green','blue']
                if enabled:keys.append('SCL' if 'SCL' in resolved['assets'] else 'scl')
                if not all(scene_path(folder,resolved,key).is_file() for key in keys):raise ValueError('Required cached source bands are unavailable.')
        except (ValueError,KeyError) as error:
            self.set_scl_state(previous);self.info(str(error)+' Use Build monthly RGB Medians after reviewing source availability.');return
        from ...core.studio_adapters.runtime_paths import imagery_rgb_dir,imagery_spectral_dir
        use={record['month']:record.get('use',True) for record in self.composites};month=(self.median_preview_result or {}).get('month');visible=self.median_preview_visible;area=self.area;derived=imagery_rgb_dir(self.project)
        self.log('Rebuilding RGB Medians locally · SCL '+('On' if enabled else 'Off')+'. Source imagery and ICESat-2 points are preserved.')
        def ready(records):
            if self._median_review_dialog:self._median_review_dialog.close()
            for record in records:record['use']=use.get(record['month'],True)
            self.invalidate_osw();self.composites=records;self.reviewed=False;self._mask_only_review=True
            if visible and month is not None:
                record=next((record for record in records if record['month']==month),None)
                if record:self._pending_mask_preview=record
            else:self.last_preview_key=None;self.refresh_preview()
            self.log('SCL '+('On' if enabled else 'Off')+' Medians ready. Review the new variant before continuing.')
        complete_all=any(record.get('spectral') for record in self.composites)
        def rebuild(log,cancel):
            records=build_months(selected,area,folder,derived,log,cancel,scl_mask=enabled)
            if complete_all:
                from ...core.studio_adapters.spectral_medians import complete_months
                records=complete_months(records,selected,area,folder,imagery_spectral_dir(self.project),log,cancel)
            return records
        self.run_job(rebuild,ready,on_error=lambda error:self.set_scl_state(previous))
    def local_imagery(self):
        paths,_=QFileDialog.getOpenFileNames(self,'Register local originals',str(self.project),'GeoTIFF (*.tif *.tiff);;All files (*)')
        if not paths:return
        import rasterio
        records=[]
        try:
            for path in paths:
                with rasterio.open(path) as src:
                    if not src.crs:raise ValueError(Path(path).name+': CRS is missing')
                    records.append({'path':path,'crs':str(src.crs),'resolution':src.res,'count':src.count,'source_date':'Unknown'})
            providers.json_atomic(self.project/'local-imagery.json',records);self.files=paths;self.local_registered=True;self.composites=[];self._mask_only_review=False;self.reviewed=False;self.atl=None;self.points_approved=False;self.map.set_points([]);self.log(f'Registered {len(paths)} local rasters. No source files modified. Source acquisition dates unknown. Use Review / exclude to accept these inputs.')
        except Exception as e:self.info(e)
    def sync_date_window(self):
        from ...core.studio_adapters.atl_times import hydrate
        hydrate(self.atl,self.project)
        days=(self.atl or {}).get('_time_days',[]);dated=[day for day in days if day is not None];slider=self.date_window
        if not dated:
            self._date_filter_source=None;self._date_filter_range=None;slider.blockSignals(True)
            try:slider.setDomain(0,0);slider.setValues(0,0)
            finally:slider.blockSignals(False)
            slider.setEnabled(False);self.date_window_label.setText('Point dates unavailable · date filter disabled' if self.atl else 'Download points to filter by date');return
        first,last=min(dated),max(dated);key=(self.atl.get('path'),self.atl.get('count'),first,last)
        if key!=self._date_filter_source:self._date_filter_source=key;self._date_filter_range=(first,last)
        lower,upper=self._date_filter_range or (first,last);lower=max(first,min(last,lower));upper=max(lower,min(last,upper));self._date_filter_range=(lower,upper)
        slider.blockSignals(True)
        try:slider.setDomain(first,last);slider.setValues(lower,upper)
        finally:slider.blockSignals(False)
        slider.setEnabled(self.job is None)
        text=QDate.fromJulianDay(lower).toString('yyyy-MM-dd')+' → '+QDate.fromJulianDay(upper).toString('yyyy-MM-dd')+' · UTC'
        missing=len(days)-len(dated)
        if missing:text+=' · Undated excluded: '+str(missing)
        self.date_window_label.setText(text);slider.setAccessibleDescription(text)
        bounds='Loaded point dates: '+QDate.fromJulianDay(first).toString('yyyy-MM-dd')+' to '+QDate.fromJulianDay(last).toString('yyyy-MM-dd')+' UTC. Download Start/End are separate.'
        slider.setToolTip(bounds+' Drag to filter locally; Left/Right moves one day.');self.date_window_label.setToolTip(bounds)
    def calendar_window_changed(self,source):
        if self.start.date()>self.end.date():
            other=self.end if source=='start' else self.start;other.blockSignals(True)
            try:other.setDate(self.start.date() if source=='start' else self.end.date())
            finally:other.blockSignals(False)
        self.invalidate_point_acceptance()
    def date_window_changed(self,lower,upper):
        if not self.atl or not self._date_filter_source:return
        self._date_filter_range=(lower,upper);self.filter_points()
    def point_date_filter(self):
        if self.is_insitu():return None
        if not self._date_filter_range:return None
        lower,upper=self._date_filter_range
        return {'start':QDate.fromJulianDay(lower).toString('yyyy-MM-dd'),'end':QDate.fromJulianDay(upper).toString('yyyy-MM-dd'),'reference':'UTC','inclusive':True}
    def ice_selection_signature(self):
        return hashlib.sha256(json.dumps({'query':self.ice_query_signature(),'point_date_filter':self.point_date_filter()},sort_keys=True).encode()).hexdigest()
    def restore_point_date_filter(self,record):
        if record is None:return True
        if not self._date_filter_source:return False
        try:
            first=QDate.fromString(record['start'],'yyyy-MM-dd');last=QDate.fromString(record['end'],'yyyy-MM-dd')
            if not first.isValid() or not last.isValid():return False
            lower,upper=first.toJulianDay(),last.toJulianDay()
            if not self.date_window.minimum<=lower<=upper<=self.date_window.maximum:return False
            self._date_filter_range=(lower,upper);self.filter_points();return True
        except (KeyError,TypeError):return False
    def ice_query_signature(self,minimum=None):
        if self.is_insitu():
            from ...core.studio_adapters.in_situ import signature
            return signature(self.area.wgs84 if self.area else None,self.area.epsg if self.area else None,(self.atl or {}).get('dataset_id'))
        data={'roi':self.area.wgs84 if self.area else None,'start':self.start.date().toString('yyyy-MM-dd'),'end':self.end.date().toString('yyyy-MM-dd'),'confidence':round(self.threshold.value() if minimum is None else minimum,2)}
        return hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest()
    def ice_result_covers_review(self):
        if self.is_insitu():return self.insitu_covers_review()
        if not self.atl:return False
        floor=self.atl.get('request_threshold')
        return isinstance(floor,(int,float)) and self.threshold.value()>=floor and self._atl_query_signature==self.ice_query_signature(floor)
    def invalidate_point_acceptance(self,*args):
        self.points_approved=False;self.update_ice_state()
    def update_ice_state(self):
        if not hasattr(self,'accept_points_button'):return
        if self.is_insitu():self.update_insitu_state();return
        if not self.atl:self.sync_date_window()
        self.date_window.setEnabled(self._date_filter_source is not None and self.job is None)
        current=self.ice_result_covers_review()
        n=len(self.accepted())
        accepted=current and n>0 and self.points_approved and '3' not in self._reset_stale
        self.accept_points_button.setEnabled(current and n>0 and self.job is None and not accepted)
        self.accept_points_button.setText('Accepted' if accepted else 'Accept points')
        self.accept_points_button.setStyleSheet('QPushButton, QPushButton:disabled {background:white;color:#20344c;font-weight:400}' if accepted else 'QPushButton {background:#176fc0;color:white;font-weight:600} QPushButton:disabled {background:#e3e8ef;color:#8894a5}')
        if self.atl is None:text='Choose confidence, then Download. No result accepted.'
        elif not current:text='Current review is not covered by this request. Download with a lower minimum or the current dates before Accept.'
        elif n==0:text='No loaded points match the current date and confidence filters.'
        elif self.points_approved:text=f'Accepted: {n:,} points for the current query.'
        else:text=f'Loaded ≥{self.atl.get("request_threshold",0):.2f}; reviewing ≥{self.threshold.value():.2f}. Accept the {n:,} displayed points without another download.'
        self.ice_status.setText(text)
        if hasattr(self,'analysis_result'):self.analysis_guard()
        if self.index==3:self.next.setEnabled(current and self.points_approved and n>0)
    def icesat(self):
        if self.is_insitu():self.load_insitu();return
        if self.job:return
        if not self.area:self.info('Choose a study polygon first.');return
        mgr=self._get_shared_sr_auth_manager()
        if mgr is not None and mgr.get_valid_session() is None and not os.environ.get('SLIDERULE_GITHUB_TOKEN','').strip():
            self.log('SlideRule Earth requires GitHub authentication — opening GitHub Sign-In dialog...')
            if not self.connect_github_auth():
                self.info('Please connect with GitHub to query ICESat-2 ATL24.')
                return
        from ...core.studio_adapters.runtime_paths import icesat_dir
        start=self.start.date().toString('yyyy-MM-dd');end=self.end.date().toString('yyyy-MM-dd')
        if start>end:self.info('Start date must not exceed end date.');return
        threshold=self.download_threshold.value();signature=self.ice_query_signature(threshold);area=self.area;folder=icesat_dir(self.project)
        self.points_approved=False;self.update_ice_state()
        self.log(f'Requesting ATL24 with confidence ≥ {threshold:.2f}. This result requires explicit Accept.')
        def ready(result):
            if result:
                result['query_signature']=signature;result['request_threshold']=threshold
                if self.threshold.value()<threshold:self.threshold.setValue(threshold)
            self.show_points(result)
        self.run_job(lambda log,cancel:providers.download_icesat(area,start,end,folder,threshold=threshold,log=log,cancelled=cancel),ready,ice=True)
    def show_points(self,result):
        self.atl=result;self._atl_query_signature=result.get('query_signature') if result else None;self._date_filter_source=None;self._date_filter_range=None;self.points_approved=False
        minimum=self.loaded_confidence_minimum()
        if minimum is not None:
            self.threshold.blockSignals(True);self.threshold.setValue(minimum);self.threshold.blockSignals(False)
        self.filter_points()
        if result:self.log(f'Loaded {result["count"]:,} ATL24 points above RGB · query confidence ≥ {result.get("request_threshold",self.threshold.value()):.2f} · UTM EPSG:{self.area.epsg if self.area else "Unknown"}. Review then Accept.')
        else:
            self.log('Verified download: no ATL24 points meet the selected dates and confidence. Adjust the query and download again.')
            self.ice_status.setText('No points meet the selected dates and confidence. Adjust and download again.')

    def accepted(self):
        if not self.atl:return []
        a=self.atl;longitude=a.get('longitude');latitude=a.get('latitude')
        if longitude is None or latitude is None:return []
        if self.is_insitu():return [(i,x,y,1.0) for i,(x,y) in enumerate(zip(longitude,latitude))]
        conf=a.get('confidence');conf=[] if conf is None else conf
        out=[];days=a.get('_time_days',[]);window=self._date_filter_range
        for i,(lon,lat) in enumerate(zip(longitude,latitude)):
            if window is not None and (i>=len(days) or days[i] is None or not window[0]<=days[i]<=window[1]):continue
            try:c=float(conf[i]) if i<len(conf) and conf[i] is not None else None
            except (TypeError,ValueError):c=None
            if c is not None and not(0<=c<=1):c=None
            if not self.filter_on.isChecked() or c is not None and c>=self.threshold.value():out.append((i,lon,lat,c))
        return out
    def loaded_confidence_minimum(self):
        values=[]
        for value in (self.atl or {}).get('confidence',[]):
            try:value=float(value)
            except (TypeError,ValueError):continue
            if math.isfinite(value) and 0<=value<=1:values.append(value)
        return min(values) if values else None
    def confidence_slider_changed(self,value):
        minimum=self.loaded_confidence_minimum()
        if minimum is None:return
        self.threshold.setValue(minimum+(1-minimum)*value/1000)

    def filter_points(self,*args):
        if not hasattr(self,'point_count'):return
        minimum=self.loaded_confidence_minimum();span=1.0-minimum if minimum is not None else 1.0
        position=0 if minimum is None or span==0 else round(1000*(self.threshold.value()-minimum)/span)
        self.confidence_slider.blockSignals(True);self.confidence_slider.setValue(max(0,min(1000,position)));self.confidence_slider.blockSignals(False)
        self.confidence_slider.setEnabled(minimum is not None and self.filter_on.isChecked())
        label='Confidence · no loaded points' if minimum is None else f'Confidence ≥ {self.threshold.value():.6g} · Min {minimum:.6g}'
        self.confidence_label.setText(label if self.filter_on.isChecked() else 'Confidence · All points')
        self.confidence_slider.setToolTip('No finite loaded confidence' if minimum is None else 'Loaded minimum: '+repr(minimum)+'; right endpoint1.0. Filters loaded points only.')
        from ...core.studio_adapters.atl_heights import hydrate
        hydrate(self.atl,self.project)
        if not self.is_insitu():self.sync_date_window()
        else:self._date_filter_range=None;self._date_filter_source=None
        self.points_approved=False;points=self.accepted();heights=(self.atl or {}).get('heights',[])
        self.map.set_points([(x,y,c) for _,x,y,c in points],[heights[i] if i<len(heights) else None for i,_,_,_ in points],(self.atl or {}).get('height_reference'),(self.atl or {}).get('height_field','ortho_h'),row_indices=[i for i,_,_,_ in points])
        if self.is_insitu() and 'points' in self.map.layers:
            self.map.layers['points']['label']='In-situ · '+str(len(points))+' points';self.map.layersChanged.emit()
            for feature in self.map._points_features:feature['properties']['sample_weight']=feature['properties'].pop('confidence',1.0)
            self.map._call('setPoints',self.map._points_features,self.map._point_meta)
        self.point_count.setText(f'Displayed: {len(points):,} / {self.atl["count"] if self.atl else 0:,}')
        self.update_ice_state()
    def save_points(self):
        if self.is_insitu():self.accept_insitu();return
        if self.job:self.info('Finish the current download before Accept.');return
        if self.atl is None or not self.ice_result_covers_review():self.info('Download points with the current confidence and dates before Accept.');return
        points=self.accepted()
        if not points:self.info('The accepted selection is empty.');return
        from ...core.studio_adapters.runtime_paths import accepted_selection_path
        sel_path=accepted_selection_path(self.project,'icesat2');sel_path.parent.mkdir(parents=True,exist_ok=True)
        providers.json_atomic(sel_path,{'source':self.atl['path'],'query_signature':self._atl_query_signature,'selection_signature':self.ice_selection_signature(),'point_date_filter':self.point_date_filter(),'download_confidence_floor':self.atl.get('request_threshold'),'project_crs':f'EPSG:{self.area.epsg}','comparison':'>=','threshold':self.threshold.value() if self.filter_on.isChecked() else None,'row_indices':[p[0] for p in points]})
        self.clear_reset_stale(3);self.points_approved=True;self.update_ice_state();self.log(f'Accepted current ATL24 result: {len(points):,} points at confidence ≥ {self.threshold.value():.2f}'+(' · '+self.date_window_label.text() if self._date_filter_range else '')+'.');self.save_project(silent=True)
    def update_deep_controls(self,*args):
        manual=self.osw_method.currentData()=='deep_reference';self.deep_controls.setVisible(manual)
        if manual and self.index==4:QTimer.singleShot(0,lambda:self.pages.widget(4).ensureWidgetVisible(self.deep_controls,0,12) if not self._closing and self.index==4 else None)
        previous=self.deep_image.currentData();self.deep_image.blockSignals(True);self.deep_image.clear()
        from .median_display import title
        for record in self.composites:
            if record.get('use',True):self.deep_image.addItem(title(record),record['path'])
        index=self.deep_image.findData(previous)
        if index>=0:self.deep_image.setCurrentIndex(index)
        self.deep_image.blockSignals(False)
        self.deep_status.setText('Deep / Dark reference drawn.' if self.deep_reference else 'No Deep / Dark reference drawn.')
    def draw_deep_reference(self):
        if self.job:return
        record=next((r for r in self.composites if r.get('use',True) and r['path']==self.deep_image.currentData()),None)
        if not self.area or not record:self.info('Review and select a monthly image first.');return
        self.clear_scene_preview();self.preview_median(record);self.map.draw_deep_reference();self.map_status.setText('Draw the Deep / Dark reference: click vertices, double-click to finish, right-click to cancel.')
    def accept_deep_reference(self,geometry):
        if self.job or self.index!=4:self.info('Draw the reference on step 5 after the current task finishes.');return
        try:
            from shapely.geometry import shape,mapping
            reference=shape(geometry)
            if reference.geom_type!='Polygon' or reference.is_empty or not reference.is_valid:raise ValueError('Draw a valid nonempty reference polygon.')
            if not self.area or not shape(self.area.wgs84).covers(reference):raise ValueError('Draw the Deep / Dark reference inside the study boundary.')
            self.invalidate_osw();self.deep_reference=mapping(reference);self.map.set_deep_reference(self.deep_reference);self.update_deep_controls();self.save_project(silent=True);self.log('Deep / Dark reference polygon saved. Generate OSW to sample each monthly image independently.')
        except Exception as error:self.info(error)
    def reset_deep_reference(self):
        if self.job:return
        if self.osw_state and self.osw_state.get('deep_reference'):self.invalidate_osw()
        self.deep_reference=None;self.map.cancel_drawing();self.map.set_deep_reference(None);self.update_deep_controls();self.save_project(silent=True)
    def clear_osw_preview(self):
        self._osw_preview=None
        if hasattr(self,'osw_toolbar'):self.osw_toolbar.hide()
        # Navigation must preserve the user's existing mask visibility.
    def invalidate_osw(self):
        self.osw_state=None;self.clear_osw_preview();self.map.set_osw(None)
        if hasattr(self,'osw_review_timer'):self.osw_review_timer.stop()
        if self._osw_review_dialog:self._osw_review_dialog.close();self._osw_review_dialog=None
        self.update_osw_state()
    def update_osw_state(self):
        if not hasattr(self,'osw_status'):return
        state=self.osw_state
        self.osw_status.setText('Accepted · one shared OSW polygon.' if state and state.get('accepted') else 'OSW polygons ready for review; no polygon accepted.' if state else 'No OSW polygon accepted. Optional step.')
        self.osw_review_button.setVisible(bool(state))
        self.osw_review_button.setEnabled(bool(state))
        self.update_processing_domain()
        self.refresh_continue()
    def complete_spectral(self):
        if not self.composites or not self.area:self.info('Build monthly RGB Medians first.');return
        from ...core.studio_adapters.mask_process import run_isolated
        from ...core.studio_adapters.runtime_paths import imagery_spectral_dir
        records=list(self.composites);items=list(self.items);area=self.area;root=area_folder(self.project,area);output=imagery_spectral_dir(self.project)
        def ready(result):self.composites=result;self.log('All spectral monthly Medians saved locally. No acquisition performed.')
        self.run_job(lambda log,cancel:run_isolated('complete_spectral',{'records':records,'items':items,'area':area,'root':str(root),'output':str(output)},log,cancel),ready)
    def generate_osw(self):
        method=self.osw_method.currentData()
        if self.osw_state and (not method or self.osw_state.get("method")==method):self.review_osw();return
        if not method:self.info('Choose one OSW method first.');return
        if method=='deep_reference' and self.deep_reference is None:self.info('Draw the Deep / Dark reference polygon first.');return
        self.start_osw(method)
    def osw(self):
        path,_=QFileDialog.getOpenFileName(self,'Existing OSW polygon',str(self.project),'Shapefile (*.shp);;GeoPackage (*.gpkg);;GeoJSON with declared CRS (*.geojson *.json)')
        if path:self.start_osw(None,path)
    def start_osw(self,method,import_path=None):
        if self.job:return
        reason=self.gate(4)
        if reason:self.info(reason);return
        if not self.composites or not any(r.get('use',True) for r in self.composites):self.info('OSW needs reviewed monthly Medians with exact cached source lineage.');return
        from ...core.studio_adapters.mask_process import run_isolated
        from ...core.studio_adapters.runtime_paths import imagery_spectral_dir
        self._pending_osw={'method':method,'import_path':import_path}
        records=list(self.composites);items=list(self.items);area=self.area;root=area_folder(self.project,area);output=project_path(self.project, 'derived/osw');spectral_output=imagery_spectral_dir(self.project);reference=self.deep_reference if method=='deep_reference' else None
        self.map.cancel_drawing()
        if self._osw_review_dialog:self._osw_review_dialog.close();self._osw_review_dialog=None
        self.log('Preparing OSW from local monthly bands. No new download.')
        def ready(result):
            self.clear_osw_preview();self.composites=result['records'];self.osw_state=result['state'];self.osw_state['method']=method or ('existing_polygon' if import_path else method);self.update_osw_state();self.log('OSW candidates ready. Review and explicitly accept one polygon for all images.');self.osw_review_timer.start(0)
        payload={'records':records,'items':items,'area':area,'root':str(root),'output':str(output),'spectral_output':str(spectral_output),'method':method,'import_path':import_path,'deep_reference':reference}
        self.run_job(lambda log,cancel:run_isolated('osw_generate',payload,log,cancel),ready)
    def review_osw(self):
        if self.job or self._closing:return
        if not self.osw_state:self.info('Generate or import an OSW polygon first.');return
        from .osw_bridge import signature,review_records
        from .osw_review import OswReviewDialog
        if self.osw_state['signature']!=signature(self.composites,self.area,self.osw_state.get('deep_reference')):self.invalidate_osw();self.info('Monthly inputs changed. Generate the OSW review again.');return
        try:payload,rows=review_records(self.osw_state,self.composites)
        except Exception as error:self.info('Could not open OSW review: '+str(error));return
        if self._osw_review_dialog:self._osw_review_dialog.close()
        dialog=OswReviewDialog(rows,payload['state']=='accepted' and '4' not in self._reset_stale,self);self._osw_review_dialog=dialog
        dialog.previewRequested.connect(self.preview_osw);dialog.candidateAccepted.connect(self.accept_osw);dialog.show();dialog.raise_()
    def preview_osw(self,row):
        from .osw_bridge import polygon
        try:geometry=polygon(row['polygon_path'])
        except Exception as error:self.info(error);return
        self.clear_scene_preview();self.preview_median(row['record']);self._osw_preview=row;self.map.set_osw(geometry);self.median_toolbar.hide();self.osw_toolbar.hide()
        from .median_display import title
        self.osw_map_label.setText('OSW polygon · '+title(row['record']))
    def accept_osw(self,candidate_id):
        if self.job or not self.osw_state:return
        from .osw_bridge import signature
        from ...core.studio_adapters.mask_process import run_isolated
        if self.osw_state['signature']!=signature(self.composites,self.area,self.osw_state.get('deep_reference')):self.invalidate_osw();self.info('Monthly inputs changed. Generate the OSW review again.');return
        state=dict(self.osw_state)
        if self._osw_review_dialog:self._osw_review_dialog.setEnabled(False)
        def ready(result):
            self.clear_osw_preview();state['accepted']=True;self.osw_state=state;self.restore_created_mask_layers();self.update_osw_state();self.update_processing_domain();self.masks_reviewed_after_reset();self.refresh_continue()
            if self._osw_review_dialog:self._osw_review_dialog.close();self._osw_review_dialog=None
            self.log('OSW accepted: one shared polygon for all selected Medians. Generated candidate files removed; imagery and imported sources preserved.')
        def failed(error):
            if self._osw_review_dialog:self._osw_review_dialog.setEnabled(True)
            self.info(error)
        payload={'state':state,'candidate_id':candidate_id,'records':list(self.composites),'area':self.area}
        self.run_job(lambda log,cancel:run_isolated('osw_accept',payload,log,cancel),ready,on_error=failed)
    def save_project(self,checked=False,silent=False):
        if self.job:return
        providers.json_atomic(self.project/'project.json',{'point_data_filter':self.point_data_filter.isChecked(),'point_source_kind':self.reference_source.currentData(),'reference_sources':self._reference_sources,'insitu_form':self.insitu_form.state(),'analysis':self.analysis_state(),'correction':self.correction_state(),'correction_inputs':self.correction_form(),'reset_stale':self._reset_stale,'reset_history':self._reset_history,'ready_composite_mode':self.ready_composite_mode,'water':self.water_state,'use_water':self.water_enabled.isChecked(),'use_osw':self.osw_enabled.isChecked(),'filtering':self.filter_controls.settings(),'layer_order':[k for k in self.map.layer_order if not k.startswith('adjust-preview:')],'layers':self.map.snapshot_layers(self.project),'pending_composite_import':getattr(self,'_pending_composite_import',None),'pending_osw':self._pending_osw,'water_method':self.water_method.currentData(),'water_threshold':self.water_threshold.value(),'schema':1,'acquisition_mode':'roi-float32-v1','area':self.area.wgs84 if self.area else None,'epsg':self.area.epsg if self.area else None,'year':self.year.currentText(),'months':self.selected_months(),'count':self.count.currentText(),'sensor':self.sensor.currentText(),'provider':self.provider.currentText(),'files':self.files,'local_registered':self.local_registered,'items':self.items,'scene_review':self.scene_panel.state(),'noaa':self.noaa_result,'composites':self.composites,'reviewed':self.reviewed,'rgb_scl_mask':self.scl_button.isChecked(),'mask_only_review':self._mask_only_review,'osw':self.osw_state,'deep_reference':self.deep_reference,'atl':self.atl,'points_approved':getattr(self,'points_approved',False),'icesat_start':self.start.date().toString('yyyy-MM-dd'),'icesat_end':self.end.date().toString('yyyy-MM-dd'),'download_threshold':self.download_threshold.value(),'point_filter_policy':'insitu-unit-weight-v1' if self.is_insitu() else 'atl24-time-subset-v3','point_date_filter':self.point_date_filter(),'filter_on':self.filter_on.isChecked(),'threshold':self.threshold.value(),'processing_result':self.processing_result,'processing_use_osw':self.processing_osw.isChecked()})
        if not silent:self.log('Project saved: '+str(self.project/'project.json'))
    def open_project(self):
        if self.job:self.info('Finish the active job first.');return
        from ...core.studio_adapters.runtime_paths import project_storage
        path,_=QFileDialog.getOpenFileName(self,'Open Bathymetrix-AI project',str(project_storage()),'Project (project.json)')
        if not path:return
        try:
            from ...core.studio_adapters.reset_store import recover
            recover(Path(path).parent)
            data=json.loads(Path(path).read_text(encoding='utf-8'))
            if data.get('schema')!=1:raise ValueError('Unsupported project version')
            saved_points=data.get('atl')
            if saved_points:
                if not isinstance(saved_points,dict):raise ValueError('Saved point data must be an object')
                required=['longitude','latitude']+([] if saved_points.get('source_kind')=='insitu' else ['confidence'])
                missing=[key for key in required if not isinstance(saved_points.get(key),list)]
                if missing or not isinstance(saved_points.get('count'),int):
                    raise ValueError('Saved point data is incomplete or invalid ('+', '.join(missing or ['count'])+'). Re-import or download the points before saving this project again.')
            area=area_from_geometry(data['area']) if data.get('area') else None
            self._identify_generation+=1
            if self._identify_job:self._identify_job.cancel.set()
            if self._info_dialog:self._info_dialog.close()
            if hasattr(self,'info_tree'):self.info_tree.clear();self.info_detail.clear()
            self.clear_scene_preview()
            self.map.clear_project_layers();self.restore_reference_controls(data);self.project=Path(path).parent;self.ready_composite_mode=bool(data.get('ready_composite_mode'));self.year.setCurrentText(data['year']);self.count.setCurrentText(data['count'])
            for i,c in enumerate(self.month_checks):c.setChecked(i+1 in data['months'])
            
            if data['sensor'] not in [self.sensor.itemText(i) for i in range(self.sensor.count())]:self.sensor.addItem(data['sensor'])
            self.sensor.setCurrentText(data['sensor']);self.provider.setCurrentText(data['provider'])
            self.local_registered=bool(data.get('local_registered'));self.area=area;self.files=[p for p in data['files'] if Path(p).is_file()];self.composites=[r for r in data.get('composites',[]) if Path(r['path']).is_file()];self.reviewed=bool(data.get('reviewed')) and bool(self.files);self._mask_only_review=bool(data.get('mask_only_review',False));self.set_scl_state(data.get('rgb_scl_mask',False));self.atl=data.get('atl');self._date_filter_source=None;self._date_filter_range=None
            if self.atl:self.atl.pop('_times_checked',None);self.atl.pop('_time_days',None)
            for field,widget in (('icesat_start',self.start),('icesat_end',self.end)):
                value=data.get(field) or (self.atl or {}).get('start' if field=='icesat_start' else 'end')
                if value:
                    date=QDate.fromString(value,'yyyy-MM-dd')
                    if not date.isValid():raise ValueError('Invalid saved ICESat-2 query date')
                    with QSignalBlocker(widget):widget.setDate(date)
            self.noaa_result=data.get('noaa')
            if self.noaa_result:
                self.noaa_status.setText(f"Saved NOAA VIIRS ranking · {len(self.noaa_result['order'])} valid months · catalog {self.noaa_result['catalog_checked_at'][:10]}")
            self.render_month_calendar();self.update_noaa_grid()
            self.show_scenes(data.get('items',[]),data.get('scene_review') or {'selected':[],'cloud_max':10})
            if any(scene_key(i) in self.scene_panel.model.selected and not eligible(i) for i in self.items):
                self.files=[];self.reviewed=False;self.composites=[];self._mask_only_review=False;self.atl=None
                self.log('Saved scene selections include coverage <=95% or unknown coverage. Review the qualified inputs again; cached originals are retained.')
            policy=data.get('point_filter_policy') in ('atl24-query-v1','atl24-subset-v2','atl24-time-subset-v3') or (self.is_insitu() and data.get('point_filter_policy')=='insitu-unit-weight-v1')
            self.download_threshold.setValue(data.get('download_threshold',(self.atl or {}).get('request_threshold',.9)))
            self.filter_on.setChecked(not self.is_insitu());self.threshold.setValue(data.get('threshold',.9) if policy else .9);self._atl_query_signature=self.atl.get('query_signature') if self.atl else None;self.filter_points()
            restored=self.restore_point_date_filter(data.get('point_date_filter')) if data.get('point_filter_policy')=='atl24-time-subset-v3' else True
            if data.get('point_filter_policy') in ('atl24-query-v1','atl24-subset-v2') and data.get('points_approved'):
                from ...core.studio_adapters.runtime_paths import accepted_selection_path
                try:previous=json.loads(accepted_selection_path(self.project).read_text(encoding='utf-8'));restored=previous.get('row_indices')==[row[0] for row in self.accepted()]
                except (OSError,ValueError):restored=False
            self.points_approved=policy and restored and data.get('points_approved',False) and bool(self.atl) and self.ice_result_covers_review() and bool(self.accepted());self.update_ice_state()
            if area:self.map.set_area(area.wgs84);self.crs.setText(f'Processing CRS: EPSG:{area.epsg}')
            else:self.map.reset_area();self.crs.setText('Processing CRS: not selected')
            if data.get('acquisition_mode')!='roi-float32-v1' and not self.local_registered:
                self.files=[];self.composites=[];self._mask_only_review=False;self.reviewed=False;self.atl=None;self.points_approved=False;self.map.set_points([])
                self.log('Previous full-tile files retained. Download again to create/reuse clipped Float32 ROI exports before review.')
            from .osw_bridge import signature,review_records
            self.deep_reference=None
            if data.get('deep_reference') and self.area:
                try:
                    from shapely.geometry import shape,mapping
                    reference=shape(data['deep_reference'])
                    if reference.geom_type!='Polygon' or reference.is_empty or not reference.is_valid or not shape(self.area.wgs84).covers(reference):raise ValueError('Invalid saved reference')
                    self.deep_reference=mapping(reference)
                except Exception:self.log('Saved Deep / Dark reference unavailable. Draw it again.')
            self.map.set_deep_reference(self.deep_reference);self.update_deep_controls()
            saved_osw=data.get('osw');self.osw_state=None
            if saved_osw and saved_osw.get('signature')==signature(self.composites,self.area,saved_osw.get('deep_reference')) and (not saved_osw.get('deep_reference') or json.dumps(saved_osw['deep_reference'],sort_keys=True)==json.dumps(self.deep_reference,sort_keys=True)):
                try:
                    run=Path(saved_osw['run']).resolve()
                    if not run.is_relative_to((project_path(self.project, 'derived/osw/runs')).resolve()):raise ValueError('OSW run points outside the project.')
                    payload,rows=review_records(saved_osw,self.composites);saved_osw['accepted']=payload['state']=='accepted';self.osw_state=saved_osw
                except Exception:self.log('Saved OSW result unavailable; original files retained. Generate or import again.')
            self.update_osw_state()
            self.water_state=data.get('water');self.water_enabled.setChecked(bool(data.get('use_water',False)));self.osw_enabled.setChecked(bool(data.get('use_osw',data.get('processing_use_osw',False))))
            self.filter_controls.restore(data.get('filtering',{}));self._pending_composite_import=data.get('pending_composite_import');self._pending_osw=data.get('pending_osw');self.update_water_methods();self.water_method.setCurrentIndex(max(0,self.water_method.findData(data.get('water_method'))));self.water_threshold.setValue(data.get('water_threshold',0));self.update_processing_domain();self.update_month_calendar();self.restore_created_mask_layers();self.map.restore_layers(data.get('layers'),self.project)
            if 'noaa' in self.map.layers:
                visible=self.map.layers['noaa']['visible'];index=self.noaa_grid_month.findData(getattr(self.map,'noaa_month',None))
                if index>=0:self.noaa_grid_month.setCurrentIndex(index);self.show_noaa_cells();self.map.set_layer_visibility('noaa',visible)
            self.point_data_filter.blockSignals(True);self.point_data_filter.setChecked(data.get('point_data_filter',True));self.point_data_filter.blockSignals(False);self.point_filter_copy()
            self.processing_result=data.get('processing_result');self.processing_osw.setChecked(data.get('processing_use_osw',bool((self.osw_state or {}).get('accepted'))));self._processing_osw_initialized=True;self.processing_update()
            self._reset_stale=data.get('reset_stale',{});self._reset_history=data.get('reset_history',[]);self._reset_fault=False;self.restore_correction(data.get('correction'));self.apply_stale_layers();self.processing_update()
            self.index=0;self.go(0);self.retain_accepted_imagery();self.map.restore_layer_order(data.get('layer_order'));self.restore_analysis(data.get('analysis'));self.restore_pause();self.log('Opened project: '+str(self.project))
        except Exception as e:self.info('Could not open project: '+str(e))
    def libraries(self):
        if self.job:self.info('Finish the active job before opening runtime management.');return
        from qgis.core import Qgis
        from qgis.PyQt.QtCore import QT_VERSION_STR, PYQT_VERSION_STR
        from ...infrastructure.dependency_manager import (
            check_all_dependencies,
            find_dependency_issues,
            format_diagnostic_report,
            generate_install_instructions,
            get_pip_install_command,
        )
        dialog=QDialog(self);dialog.setWindowTitle('Runtime Libraries & pip Guide');dialog.resize(680,480);layout=QVBoxLayout(dialog)
        header=QLabel();header.setWordWrap(True);layout.addWidget(header)
        pip_box=QLineEdit();pip_box.setReadOnly(True);layout.addWidget(pip_box)
        copy_btn=QPushButton('Copy pip Command');layout.addWidget(copy_btn)
        text=QTextEdit();text.setReadOnly(True);layout.addWidget(text)
        def _refresh():
            results=check_all_dependencies(verify_import=True,verify_binary=True)
            issues=find_dependency_issues(results)
            pip_cmd=get_pip_install_command(results)
            qgis_ver=getattr(Qgis,'QGIS_VERSION','Unknown')
            qt_info=f'PyQt {PYQT_VERSION_STR} (Qt {QT_VERSION_STR})'
            if issues:
                names=', '.join(f'{r.spec.distribution} ({r.status})' for r in issues)
                header.setText(f'QGIS {qgis_ver} | {qt_info}\nMissing / incompatible libraries: {names}\nReview installation and repair guidance below:')
                pip_box.setText(pip_cmd or generate_install_instructions(issues))
                pip_box.setVisible(True);copy_btn.setVisible(bool(pip_cmd))
            else:
                header.setText(f'QGIS {qgis_ver} | {qt_info}\nNo missing or incompatible libraries detected by the selected checks.')
                pip_box.setText('');pip_box.setVisible(False);copy_btn.setVisible(False)
            text.setPlainText(format_diagnostic_report(results,include_instructions=True))
        copy_btn.clicked.connect(lambda:QApplication.clipboard().setText(pip_box.text()) if QApplication.clipboard() else None)
        _refresh()
        self.button(layout,'Re-check runtime libraries',_refresh)
        dialog.exec()
    def closeEvent(self,event):
        if self.job:self.info('Wait for the current task, or cancel it before closing.');event.ignore();return
        self._identify_generation+=1
        if self._identify_job:self._identify_job.cancel.set()
        if self._info_dialog:self._info_dialog.close()
        self._closing=True
        if hasattr(self,'_exec_controller'):self._exec_controller.unsubscribe(self._on_exec_snapshot_worker)
        self.ui_localizer.close();self.elapsed_timer.stop();self.osw_review_timer.stop()
        if hasattr(self,'_scroll_timer'):self._scroll_timer.stop()
        self.clear_scene_preview();self.save_project(silent=True);event.accept()

BathymetrixStudioWindow = Window

def configure_app(app):
    # Explicit Windows font registration also makes headless Qt render checks readable.
    font=Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'/'segoeui.ttf'
    if font.exists():QFontDatabase.addApplicationFont(str(font))
    app.setFont(QFont('Segoe UI',10));app.setApplicationName('Bathymetrix-AI Studio');app.setStyle('Fusion')
    from .branding import configure
    configure(app)
    app.setStyleSheet('QWidget {font-family:"Segoe UI";font-size:13px;color:#20344c} QMainWindow,QDialog {background:#f3f6fa} QPushButton {padding:8px;border:1px solid #cbd6e3;border-radius:5px;background:white} QPushButton:hover {background:#e5effa} QPushButton:disabled {color:#8894a5} QComboBox,QDateEdit,QDoubleSpinBox {padding:7px;background:white} QTextEdit,QTableWidget {background:white;border:1px solid #d8e1eb} QLabel {padding:3px} QCheckBox {padding:5px}')

def main():
    app=QApplication(sys.argv);configure_app(app)
    from .branding import splash
    identity=splash(app);window=Window();window.show();QTimer.singleShot(900,lambda:identity.finish(window))
    return app.exec()
