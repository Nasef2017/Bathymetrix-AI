# -*- coding: utf-8 -*-
"""
qgis_interface/studio/studio_dock.py

Coordinated QGIS Studio workspace manager & standalone fallback dock:
  - In full QGIS (with a QMainWindow), mounts ONE shared BathymetrixStudioWindow
    session across:
      * Left native QDockWidget   (BathymetrixStudioLeftDock)   : Steps, Layers, Info, Nav
      * Central stacked workspace (BathymetrixStudioCentralStack): Studio Map (preserving
        QGIS's original QgsMapCanvas untouched at stack index 0)
      * Right native QDockWidget  (BathymetrixStudioRightDock)  : Actions, Monitor, Log, Controls
  - Preserves project state, maps, and background jobs across hide/show, toggle,
    and dock drag/float. Restores QGIS's original canvas and docks cleanly on deactivate/unload.
  - When no QMainWindow host exists (standalone tests), falls back to single QDockWidget
    hosting the 3-pane QSplitter without any global QGIS styling mutation.
"""

from typing import Optional

from .qt_compat import QDockWidget, QEvent, QMainWindow, QObject, QStackedWidget, QTimer, Qt, QWidget
from .studio_widget import BathymetrixStudioWindow


_SCOPED_PANEL_CSS = """
#BathymetrixStudioLeftDock, #BathymetrixStudioLeftDock QWidget,
#BathymetrixStudioRightDock, #BathymetrixStudioRightDock QWidget,
#BathymetrixStudioCenterPanel, #BathymetrixStudioCenterPanel QWidget,
#BathymetrixStudioDock, #BathymetrixStudioDock QWidget {
    font-family: "Segoe UI";
    font-size: 13px;
    color: #20344c;
}
#BathymetrixStudioLeftDock > QWidget,
#BathymetrixStudioRightDock > QWidget,
#BathymetrixStudioCenterPanel,
#BathymetrixStudioDock BathymetrixStudioWindow {
    background: #f3f6fa;
}
#BathymetrixStudioLeftDock QPushButton,
#BathymetrixStudioRightDock QPushButton,
#BathymetrixStudioCenterPanel QPushButton,
#BathymetrixStudioDock QPushButton {
    padding: 6px 8px;
    border: 1px solid #cbd6e3;
    border-radius: 5px;
    background: white;
}
#BathymetrixStudioLeftDock QPushButton:hover,
#BathymetrixStudioRightDock QPushButton:hover,
#BathymetrixStudioCenterPanel QPushButton:hover,
#BathymetrixStudioDock QPushButton:hover {
    background: #e5effa;
}
#BathymetrixStudioLeftDock QPushButton:disabled,
#BathymetrixStudioRightDock QPushButton:disabled,
#BathymetrixStudioCenterPanel QPushButton:disabled,
#BathymetrixStudioDock QPushButton:disabled {
    color: #8894a5;
}
#BathymetrixStudioLeftDock QComboBox,
#BathymetrixStudioLeftDock QDateEdit,
#BathymetrixStudioLeftDock QDoubleSpinBox,
#BathymetrixStudioRightDock QComboBox,
#BathymetrixStudioDock QComboBox,
#BathymetrixStudioDock QDateEdit,
#BathymetrixStudioDock QDoubleSpinBox {
    padding: 5px 7px;
    background: white;
}
#BathymetrixStudioLeftDock QTextEdit,
#BathymetrixStudioLeftDock QTableWidget,
#BathymetrixStudioRightDock QTextEdit,
#BathymetrixStudioRightDock QTableWidget,
#BathymetrixStudioCenterPanel QTableWidget,
#BathymetrixStudioDock QTextEdit,
#BathymetrixStudioDock QTableWidget {
    background: white;
    border: 1px solid #d8e1eb;
}
#BathymetrixStudioLeftDock QLabel,
#BathymetrixStudioRightDock QLabel,
#BathymetrixStudioCenterPanel QLabel,
#BathymetrixStudioDock QLabel {
    padding: 2px;
}
#BathymetrixStudioLeftDock QCheckBox,
#BathymetrixStudioRightDock QCheckBox,
#BathymetrixStudioDock QCheckBox {
    padding: 4px;
}
#BathymetrixStudioCenterPanel QSplitter::handle:vertical,
#BathymetrixStudioDock QSplitter::handle:vertical {
    background: #e1e8f0;
    border-top: 1px solid #cbd6e3;
    border-bottom: 1px solid #cbd6e3;
    min-height: 6px;
}
#BathymetrixStudioCenterPanel QSplitter::handle:vertical:hover,
#BathymetrixStudioDock QSplitter::handle:vertical:hover {
    background: #bfd4eb;
}
"""


def _dock_features():
    feat_enum = getattr(QDockWidget, "DockWidgetFeature", QDockWidget)
    return (
        getattr(feat_enum, "DockWidgetClosable")
        | getattr(feat_enum, "DockWidgetMovable")
        | getattr(feat_enum, "DockWidgetFloatable")
    )


def _dock_area(name: str):
    area_enum = getattr(Qt, "DockWidgetArea", Qt)
    return getattr(area_enum, name)


def _dispose_studio_window(studio: Optional[BathymetrixStudioWindow], cancel_jobs: bool = False) -> None:
    if studio is None:
        return
    if cancel_jobs:
        if getattr(studio, "job", None) is not None:
            try:
                studio.cancel_job()
            except Exception:
                pass
        if getattr(studio, "preview_job", None) is not None:
            try:
                studio.preview_job.cancel.set()
            except Exception:
                pass
    studio._closing = True
    ctrl = getattr(studio, "_exec_controller", None)
    cb = getattr(studio, "_on_exec_snapshot_worker", None)
    if ctrl is not None and cb is not None:
        try:
            ctrl.unsubscribe(cb)
        except Exception:
            pass
    for attr in ("ui_localizer",):
        obj = getattr(studio, attr, None)
        if obj is not None:
            try:
                obj.close()
            except Exception:
                pass
    for attr in ("elapsed_timer", "osw_review_timer", "preview_timer"):
        t = getattr(studio, attr, None)
        if t is not None:
            try:
                t.stop()
            except Exception:
                pass
    try:
        studio.clear_scene_preview()
    except Exception:
        pass
    try:
        studio.save_project(silent=True)
    except Exception:
        pass


class _StudioSubDock(QDockWidget):
    """Hide-on-close QDockWidget hosting one panel of the shared Studio session."""

    def __init__(self, title: str, object_name: str, manager, parent=None):
        super().__init__(title, parent)
        self.setObjectName(object_name)
        self._manager = manager
        self._allow_destroy = False
        self.setFeatures(_dock_features())
        self.setAllowedAreas(_dock_area("LeftDockWidgetArea") | _dock_area("RightDockWidgetArea"))
        self.setMinimumSize(220, 180)
        self.setStyleSheet(_SCOPED_PANEL_CSS)

    def closeEvent(self, event):
        if self._allow_destroy or getattr(self._manager, "_unloading", False):
            event.accept()
            return
        studio = getattr(self._manager, "studio", None)
        if studio is not None:
            try:
                studio.save_project(silent=True)
            except Exception:
                pass
        self.hide()
        event.ignore()
        manager = self._manager
        if (
            manager is not None
            and getattr(manager, "is_active", False)
            and not getattr(manager, "_unloading", False)
        ):
            sibling = manager.right_dock if self is getattr(manager, "left_dock", None) else manager.left_dock
            if sibling is None or not sibling.isVisible():
                QTimer.singleShot(0, manager.deactivate)


class _StudioMainWindowCloseFilter(QObject):
    """Restores original QGIS docks & canvas before QMainWindow.closeEvent persists layout state."""

    def __init__(self, manager, parent=None):
        super().__init__(parent)
        self._manager = manager

    def eventFilter(self, obj, event):
        close_type = getattr(getattr(QEvent, "Type", QEvent), "Close", None)
        if (
            obj is getattr(self._manager, "main_window", None)
            and close_type is not None
            and event.type() == close_type
        ):
            if getattr(self._manager, "is_active", False) and not getattr(self._manager, "_unloading", False):
                try:
                    self._manager.deactivate()
                except Exception:
                    pass
        return False


class BathymetrixStudioWorkspaceManager:
    """
    Native QGIS Left / Center / Right coordinated workspace controller for one shared
    BathymetrixStudioWindow instance.
    """

    def __init__(self, main_window: QMainWindow, iface=None, on_state_changed=None):
        self.main_window = main_window
        self.iface = iface
        self._on_state_changed = on_state_changed
        self._active = False
        self._unloading = False

        self.studio: Optional[BathymetrixStudioWindow] = None
        self.left_dock: Optional[_StudioSubDock] = None
        self.right_dock: Optional[_StudioSubDock] = None
        self.central_stack: Optional[QStackedWidget] = None
        self._original_central: Optional[QWidget] = None

        self._saved_qgis_state = None
        self._saved_dock_visibility = {}
        self._saved_dock_sizes = {}
        self._saved_studio_geometry = None
        self._has_laid_out_once = False
        self._studio_docks_attached = False

        self._main_close_filter = _StudioMainWindowCloseFilter(self, self.main_window)
        try:
            self.main_window.installEventFilter(self._main_close_filter)
        except Exception:
            self._main_close_filter = None

        self._init_studio_and_docks()

    def _init_studio_and_docks(self) -> None:
        self.studio = BathymetrixStudioWindow()
        self._bind_studio(self.studio)

        self.left_dock = _StudioSubDock(
            "Bathymetrix-AI Studio — Steps & Layers",
            "BathymetrixStudioLeftDock",
            self,
            self.main_window,
        )
        self.left_dock.setWidget(self.studio.left_panel)

        self.right_dock = _StudioSubDock(
            "Bathymetrix-AI Studio — Log & Controls",
            "BathymetrixStudioRightDock",
            self,
            self.main_window,
        )
        self.right_dock.setWidget(self.studio.right_panel)

        # Hide initially and keep detached from QMainWindow until activated so
        # QGIS never persists Studio docks into its global UI/state layout.
        self.left_dock.hide()
        self.right_dock.hide()

    def _attach_studio_docks(self) -> None:
        left_area = _dock_area("LeftDockWidgetArea")
        right_area = _dock_area("RightDockWidgetArea")
        if self.left_dock is not None and not self._studio_docks_attached:
            self.left_dock.setFloating(False)
            self.main_window.addDockWidget(left_area, self.left_dock)
        if self.right_dock is not None and not self._studio_docks_attached:
            self.right_dock.setFloating(False)
            self.main_window.addDockWidget(right_area, self.right_dock)
        self._studio_docks_attached = True

    def _detach_studio_docks(self) -> None:
        for dock in (self.left_dock, self.right_dock):
            if dock is None:
                continue
            try:
                dock.hide()
            except Exception:
                pass
            if self._studio_docks_attached:
                try:
                    self.main_window.removeDockWidget(dock)
                except Exception:
                    pass
        self._studio_docks_attached = False

    def _bind_studio(self, studio: BathymetrixStudioWindow) -> None:
        studio._workspace_host = self
        studio.set_workspace_callbacks(
            exit_cb=self.deactivate,
            reset_cb=self.reset_layout,
            hosted=True,
        )
        studio.center_panel.setStyleSheet(_SCOPED_PANEL_CSS)

    def _ensure_central_stack(self) -> None:
        if self.central_stack is not None:
            return
        current_central = self.main_window.centralWidget()
        if current_central is self.central_stack:
            return
        # takeCentralWidget transfers ownership without deleting QGIS's QgsMapCanvas
        old = self.main_window.takeCentralWidget()
        self._original_central = old
        stack = QStackedWidget(self.main_window)
        stack.setObjectName("BathymetrixStudioCentralStack")
        if old is not None:
            stack.addWidget(old)
        stack.addWidget(self.studio.center_panel)
        stack.setCurrentWidget(old if old is not None else self.studio.center_panel)
        self.central_stack = stack
        self.main_window.setCentralWidget(stack)

    @property
    def is_active(self) -> bool:
        return self._active

    def _snapshot_and_hide_qgis_docks(self) -> None:
        # Ensure Studio docks are detached before capturing QGIS's native dock state
        self._detach_studio_docks()
        try:
            self._saved_qgis_state = self.main_window.saveState()
        except Exception:
            self._saved_qgis_state = None
        self._saved_dock_visibility = {}
        self._saved_dock_sizes = {}
        left_area = _dock_area("LeftDockWidgetArea")
        right_area = _dock_area("RightDockWidgetArea")
        top_area = _dock_area("TopDockWidgetArea")
        for dock in self.main_window.findChildren(QDockWidget):
            if dock in (self.left_dock, self.right_dock):
                continue
            self._saved_dock_visibility[id(dock)] = (dock, dock.isVisible())
            try:
                area = self.main_window.dockWidgetArea(dock)
            except Exception:
                area = None
            if dock.isVisible() and not dock.isFloating() and area in (left_area, right_area):
                self._saved_dock_sizes[id(dock)] = (dock, area, dock.width())
            if dock.isVisible() and area in (left_area, right_area, top_area):
                dock.hide()

    def _restore_qgis_docks(self) -> None:
        self._detach_studio_docks()
        if self._saved_qgis_state is not None:
            try:
                self.main_window.restoreState(self._saved_qgis_state)
            except Exception:
                pass
        for dock, was_visible in self._saved_dock_visibility.values():
            try:
                if dock is not None and dock.parent() is not None:
                    dock.setVisible(bool(was_visible))
            except RuntimeError:
                pass
        # Re-apply exact pre-Studio widths to visible left/right docks so Studio's
        # panel minimum widths cannot leave QGIS panels oversized.
        try:
            lr_docks = []
            lr_sizes = []
            for dock, _area, width in self._saved_dock_sizes.values():
                if dock is not None and dock.parent() is not None and dock.isVisible() and not dock.isFloating() and width > 0:
                    lr_docks.append(dock)
                    lr_sizes.append(int(width))
            if lr_docks:
                self.main_window.resizeDocks(lr_docks, lr_sizes, Qt.Horizontal)
        except Exception:
            pass
        self._saved_qgis_state = None
        self._saved_dock_visibility = {}
        self._saved_dock_sizes = {}

    def _apply_default_dock_sizes(self) -> None:
        total_w = max(800, self.main_window.width() or 1366)
        left_w = min(335, max(324, int(total_w * 0.232)))
        right_w = min(330, max(280, int(total_w * 0.218)))
        try:
            docks = [d for d in (self.left_dock, self.right_dock) if d is not None]
            sizes = ([left_w] if self.left_dock is not None else []) + ([right_w] if self.right_dock is not None else [])
            if docks:
                self.main_window.resizeDocks(docks, sizes, Qt.Horizontal)
        except Exception:
            pass

    def activate(self) -> "BathymetrixStudioWorkspaceManager":
        if self._unloading:
            return self
        self._ensure_central_stack()
        if not self._active:
            self._snapshot_and_hide_qgis_docks()
        self._attach_studio_docks()
        if self.left_dock is not None:
            self.left_dock.show()
            self.left_dock.raise_()
        if self.right_dock is not None:
            self.right_dock.show()
            self.right_dock.raise_()
        if self.central_stack is not None and self.studio is not None:
            self.central_stack.setCurrentWidget(self.studio.center_panel)
            self.studio.center_panel.show()
        if not self._has_laid_out_once:
            self._apply_default_dock_sizes()
            QTimer.singleShot(0, self._apply_default_dock_sizes)
            self._has_laid_out_once = True
        self._active = True
        if callable(self._on_state_changed):
            self._on_state_changed(True)
        return self

    def deactivate(self) -> None:
        if not self._active:
            return
        if self.studio is not None:
            try:
                self.studio.save_project(silent=True)
            except Exception:
                pass
        if self.central_stack is not None and self._original_central is not None:
            self.central_stack.setCurrentWidget(self._original_central)
            self._original_central.show()
            self.central_stack.show()
        self._restore_qgis_docks()
        self._active = False
        if callable(self._on_state_changed):
            self._on_state_changed(False)

    def reset_layout(self) -> None:
        """
        Restore default Left / Center / Right Studio panel arrangement cleanly
        without modifying project state, outputs, map layers/extent, or active jobs.
        """
        self._ensure_central_stack()
        if not self._active:
            self._snapshot_and_hide_qgis_docks()
        self._attach_studio_docks()
        left_area = _dock_area("LeftDockWidgetArea")
        right_area = _dock_area("RightDockWidgetArea")
        if self.left_dock is not None:
            self.left_dock.setFloating(False)
            self.main_window.addDockWidget(left_area, self.left_dock)
            self.left_dock.show()
            self.left_dock.raise_()
        if self.right_dock is not None:
            self.right_dock.setFloating(False)
            self.main_window.addDockWidget(right_area, self.right_dock)
            self.right_dock.show()
            self.right_dock.raise_()
        if self.central_stack is not None and self.studio is not None:
            self.central_stack.setCurrentWidget(self.studio.center_panel)
            self.studio.center_panel.show()
        self._apply_default_dock_sizes()
        QTimer.singleShot(0, self._apply_default_dock_sizes)
        if self.studio is not None and hasattr(self.studio, "bottom_split"):
            try:
                bar_h = 76 if getattr(self.studio, "confidence_toolbar", None) and self.studio.confidence_toolbar.isVisible() else 44
                self.studio.bottom_split.setSizes([520, bar_h])
            except Exception:
                pass
        self._active = True
        if callable(self._on_state_changed):
            self._on_state_changed(True)

    def replace_studio_window(self, language_text: str = "English", map_language_text: Optional[str] = None, project_folder=None) -> None:
        old = self.studio
        if old is not None:
            if getattr(old, "job", None) or getattr(old, "preview_job", None):
                old.info("Finish the active task before creating a new project.")
                return
            _dispose_studio_window(old, cancel_jobs=False)

        fresh = BathymetrixStudioWindow(project_folder=project_folder)
        self._bind_studio(fresh)
        if language_text:
            fresh.language.setCurrentText(language_text)
        self.studio = fresh

        if self.left_dock is not None:
            self.left_dock.setWidget(fresh.left_panel)
        if self.right_dock is not None:
            self.right_dock.setWidget(fresh.right_panel)
        if self.central_stack is not None:
            if old is not None and self.central_stack.indexOf(old.center_panel) >= 0:
                self.central_stack.removeWidget(old.center_panel)
            self.central_stack.addWidget(fresh.center_panel)
            if self._active:
                self.central_stack.setCurrentWidget(fresh.center_panel)

        fresh.log("New project: " + str(fresh.project))
        if old is not None:
            old.deleteLater()

    def shutdown_for_unload(self) -> None:
        """Called from plugin unload() to restore QGIS centralWidget, docks, and clean timers."""
        was_active = bool(self._active)
        self._unloading = True
        self._active = False
        if getattr(self, "_main_close_filter", None) is not None:
            try:
                self.main_window.removeEventFilter(self._main_close_filter)
            except Exception:
                pass
            self._main_close_filter = None
        studio = self.studio
        _dispose_studio_window(studio, cancel_jobs=True)

        # Restore original QGIS centralWidget safely without deleting QGIS's QgsMapCanvas
        if self.central_stack is not None:
            orig = self._original_central
            if orig is not None:
                try:
                    self.central_stack.setCurrentWidget(orig)
                except Exception:
                    pass
                try:
                    self.central_stack.removeWidget(orig)
                except Exception:
                    pass
                try:
                    if self.main_window.centralWidget() is self.central_stack:
                        self.main_window.setCentralWidget(orig)
                except Exception:
                    pass
                try:
                    orig.show()
                except Exception:
                    pass
                self._original_central = None
            try:
                if studio is not None and self.central_stack.indexOf(studio.center_panel) >= 0:
                    self.central_stack.removeWidget(studio.center_panel)
            except Exception:
                pass
            if self.main_window.centralWidget() is not self.central_stack:
                self.central_stack.deleteLater()
            self.central_stack = None

        if was_active:
            self._restore_qgis_docks()
        else:
            self._detach_studio_docks()

        for dock_attr in ("left_dock", "right_dock"):
            dock = getattr(self, dock_attr, None)
            if dock is not None:
                dock._allow_destroy = True
                try:
                    dock.close()
                except Exception:
                    pass
                try:
                    self.main_window.removeDockWidget(dock)
                except Exception:
                    pass
                dock.deleteLater()
                setattr(self, dock_attr, None)

        if studio is not None:
            studio.deleteLater()
            self.studio = None


class BathymetrixStudioDock(QDockWidget):
    """Standalone single-dock fallback container when no QMainWindow host exists."""

    def __init__(self, parent=None):
        super().__init__("Bathymetrix-AI Studio", parent)
        self.setObjectName("BathymetrixStudioDock")
        self.setFeatures(_dock_features())
        all_areas = _dock_area("AllDockWidgetAreas")
        if all_areas is not None:
            self.setAllowedAreas(all_areas)
        self.setMinimumSize(0, 0)
        self.setStyleSheet(_SCOPED_PANEL_CSS)

        self.studio = BathymetrixStudioWindow()
        win_flags = getattr(Qt, "WindowType", Qt)
        widget_flag = getattr(win_flags, "Widget", None)
        if widget_flag is not None:
            self.studio.setWindowFlags(widget_flag)
        self.studio.set_workspace_callbacks(hosted=False)
        self.setWidget(self.studio)

    def replace_studio_window(self, language_text: str = "English", map_language_text: Optional[str] = None, project_folder=None) -> None:
        old = self.studio
        if old is not None:
            if getattr(old, "job", None) or getattr(old, "preview_job", None):
                old.info("Finish the active task before creating a new project.")
                return
            _dispose_studio_window(old, cancel_jobs=False)

        fresh = BathymetrixStudioWindow(project_folder=project_folder)
        win_flags = getattr(Qt, "WindowType", Qt)
        widget_flag = getattr(win_flags, "Widget", None)
        if widget_flag is not None:
            fresh.setWindowFlags(widget_flag)
        fresh.set_workspace_callbacks(hosted=False)
        if language_text:
            fresh.language.setCurrentText(language_text)
        self.studio = fresh
        self.setWidget(fresh)
        fresh.log("New project: " + str(fresh.project))
        if old is not None:
            old.deleteLater()

    def closeEvent(self, event):
        if getattr(self, "_allow_destroy", False):
            if self.studio is not None:
                self.studio.save_project(silent=True)
            event.accept()
            return
        if self.studio is not None:
            self.studio.save_project(silent=True)
        self.hide()
        event.ignore()

    def shutdown_for_unload(self) -> None:
        self._allow_destroy = True
        _dispose_studio_window(self.studio, cancel_jobs=True)
        self.close()
