# -*- coding: utf-8 -*-
"""Bathymetrix-AI QGIS Plugin Lifecycle, Provider Registration & Dependency Integration."""
import os

from qgis.core import Qgis, QgsApplication
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)

try:
    from qgis.PyQt.QtGui import QAction
except ImportError:
    from qgis.PyQt.QtWidgets import QAction

from .infrastructure.dependency_manager import (
    DependencyCategory,
    DependencyStatus,
    check_all_dependencies,
    check_startup_dependencies,
    find_dependency_issues,
    format_diagnostic_report,
    generate_install_instructions,
    get_pip_install_command,
    log_startup_summary_once,
)


def _exec_dialog(dialog) -> int:
    fn = getattr(dialog, "exec", None) or getattr(dialog, "exec_")
    return fn()


class SdbToolsPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.provider = None
        self.s2_action = None
        self.s2_dialog = None
        self.studio_action = None
        self.studio_reset_action = None
        self.libraries_action = None
        self.studio_dock = None
        self.studio_workspace = None
        self.dependencies_met = True
        self._startup_dep_results = []

    def check_dependencies(self, *, verify_import: bool = False, verify_binary: bool = False):
        """
        Return list of missing/incompatible algorithm-specific requirement strings.
        Lightweight metadata/spec check by default; set verify_import/verify_binary for deep checks.
        """
        results = check_all_dependencies(
            categories=(DependencyCategory.CORE, DependencyCategory.ALGORITHM),
            verify_import=verify_import,
            verify_binary=verify_binary,
        )
        return [
            f"{r.spec.distribution}{r.spec.required_version}" if r.spec.required_version else r.spec.distribution
            for r in results
            if r.status in (
                DependencyStatus.MISSING,
                DependencyStatus.VERSION_INCOMPATIBLE,
                DependencyStatus.IMPORT_FAILED,
                DependencyStatus.BINARY_INCOMPATIBLE,
            )
            and r.spec.pip_installable
        ]

    def get_dependency_report(self, *, verify_import: bool = True, verify_binary: bool = True) -> str:
        """Generate full diagnostic report across Core, Algorithm-Specific, and Optional dependencies."""
        results = check_all_dependencies(verify_import=verify_import, verify_binary=verify_binary)
        return format_diagnostic_report(results, include_instructions=True)

    def initGui(self):
        # Lightweight startup validation (never executes heavy C-extension imports at startup)
        self._startup_dep_results = check_startup_dependencies()
        core_failures = [
            r for r in self._startup_dep_results
            if r.spec.category == DependencyCategory.CORE and r.status != DependencyStatus.AVAILABLE
        ]
        if core_failures:
            self.dependencies_met = False
            msg = QMessageBox(self.iface.mainWindow() if self.iface else None)
            msg.setIcon(QMessageBox.Icon.Critical if hasattr(QMessageBox, "Icon") else QMessageBox.Critical)
            msg.setWindowTitle("Bathymetrix-AI Core Dependency Error")
            msg.setText(
                "<b>Bathymetrix-AI failed core QGIS environment verification.</b><br><br>"
                + generate_install_instructions(core_failures).replace("\n", "<br>")
            )
            _exec_dialog(msg)
            return

        # Log missing/incompatible algorithm-specific deps once without blocking plugin load
        log_startup_summary_once(self._startup_dep_results)
        startup_issues = find_dependency_issues(self._startup_dep_results)
        if startup_issues:
            self._notify_missing_dependencies_banner(startup_issues)

        from .qgis_interface.provider import SdbProvider
        self.provider = SdbProvider()
        QgsApplication.processingRegistry().addProvider(self.provider)
        self.dependencies_met = True

        # Keep one toolbar launcher. The downloader remains in Processing;
        # its standalone dialog is retained for compatibility, without a UI action.
        self.s2_action = None

        # Register Bathymetrix-AI Studio Dock Action
        studio_icon_path = os.path.join(
            os.path.dirname(__file__),
            "qgis_interface",
            "studio",
            "resources",
            "brand",
            "bathymetrix-studio-icon.png",
        )
        if not os.path.isfile(studio_icon_path):
            studio_icon_path = os.path.join(os.path.dirname(__file__), "icon.png")
        self.studio_action = QAction(
            QIcon(studio_icon_path),
            "Bathymetrix-AI Studio",
            self.iface.mainWindow() if self.iface else None,
        )
        self.studio_action.setCheckable(True)
        self.studio_action.setToolTip(
            "Activate or deactivate Bathymetrix-AI Studio Workspace (Left workflow, Center map, Right log/controls)"
        )
        self.studio_action.triggered.connect(self.toggle_studio)
        self.studio_reset_action = QAction(
            "Reset Studio Layout",
            self.iface.mainWindow() if self.iface else None,
        )
        self.studio_reset_action.setToolTip(
            "Restore default Studio Left, Center, Right layout without changing project, results, or running tasks"
        )
        self.studio_reset_action.triggered.connect(self.reset_studio_layout)
        if self.iface:
            self.iface.addPluginToMenu("Bathymetrix-AI", self.studio_action)
            self.iface.addPluginToMenu("Bathymetrix-AI", self.studio_reset_action)
            self.libraries_action = QAction("Check libraries", self.iface.mainWindow())
            self.libraries_action.triggered.connect(lambda checked=False: self.show_dependencies_dialog())
            self.iface.addPluginToMenu("Bathymetrix-AI", self.libraries_action)
            self.iface.addToolBarIcon(self.studio_action)

    def _notify_missing_dependencies_banner(self, issues) -> None:
        """Surface a non-blocking QGIS messageBar warning with pip command button when libs are missing."""
        if not self.iface or not issues:
            return
        try:
            bar = self.iface.messageBar()
            if bar is None:
                return
            missing_names = ", ".join(r.spec.distribution for r in issues)
            widget = bar.createMessage(
                "Bathymetrix-AI — Missing Libraries",
                f"Missing/incompatible: {missing_names}. Open the library report for safe installation or repair instructions.",
            )
            btn = QPushButton("Check libraries")
            btn.clicked.connect(lambda: self.show_dependencies_dialog(startup_warning=True))
            widget.layout().addWidget(btn)
            bar.pushWidget(widget, getattr(Qgis, "Warning", 1), duration=0)
        except Exception:
            pass

    def show_dependencies_dialog(self, results=None, startup_warning: bool = False) -> None:
        """Display dependency status and a copyable pip install command (never auto-installs silently)."""
        parent = self.iface.mainWindow() if self.iface else None
        dialog = QDialog(parent)
        dialog.setWindowTitle("Bathymetrix-AI — Dependencies & pip Guide")
        dialog.resize(740, 500)
        layout = QVBoxLayout(dialog)

        header = QLabel()
        header.setWordWrap(True)
        layout.addWidget(header)

        pip_row = QHBoxLayout()
        pip_box = QLineEdit()
        pip_box.setReadOnly(True)
        copy_btn = QPushButton("Copy pip Command")
        copy_btn.clicked.connect(
            lambda: QApplication.clipboard().setText(pip_box.text()) if QApplication.clipboard() else None
        )
        pip_row.addWidget(pip_box, 1)
        pip_row.addWidget(copy_btn)
        layout.addLayout(pip_row)

        report_view = QTextEdit()
        report_view.setReadOnly(True)
        layout.addWidget(report_view, 1)

        btn_row = QHBoxLayout()
        recheck_btn = QPushButton("Re-check Dependencies")
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(dialog.accept)
        btn_row.addWidget(recheck_btn)
        btn_row.addStretch(1)
        btn_row.addWidget(close_btn)
        layout.addLayout(btn_row)

        def _populate(cur_results):
            issues = find_dependency_issues(cur_results)
            pip_cmd = get_pip_install_command(cur_results)
            if issues:
                names = ", ".join(f"{r.spec.distribution} ({r.status})" for r in issues)
                header.setText(
                    f"<b>Missing or incompatible Python libraries detected:</b> {names}<br>"
                    "Review the diagnostic report. Install only missing compatible packages in the QGIS environment; nothing is installed automatically."
                )
                header.setStyleSheet("color: #92400E; background: #FEF3C7; padding: 8px; border-radius: 4px;")
                pip_box.setText(pip_cmd or generate_install_instructions(issues))
                pip_box.setVisible(True)
                copy_btn.setVisible(bool(pip_cmd))
            else:
                header.setText("<b>No missing or incompatible libraries detected by the selected checks.</b>")
                header.setStyleSheet("color: #065F46; background: #D1FAE5; padding: 8px; border-radius: 4px;")
                pip_box.setText("")
                pip_box.setVisible(False)
                copy_btn.setVisible(False)
            report_view.setPlainText(format_diagnostic_report(cur_results, include_instructions=True))

        recheck_btn.clicked.connect(
            lambda: _populate(check_all_dependencies(verify_import=True, verify_binary=True))
        )
        initial_results = results if results is not None else check_all_dependencies(verify_import=True, verify_binary=True)
        _populate(initial_results)
        _exec_dialog(dialog)

    def open_sentinel2_downloader(self):
        from .qgis_interface.sentinel2_downloader_dialog import Sentinel2DownloaderDialog
        if self.s2_dialog is None:
            self.s2_dialog = Sentinel2DownloaderDialog(
                self.iface, self.iface.mainWindow() if self.iface else None
            )
        self.s2_dialog.show()
        self.s2_dialog.raise_()
        self.s2_dialog.activateWindow()

    def _on_studio_workspace_state(self, active: bool) -> None:
        if self.studio_action is not None:
            blocked = self.studio_action.blockSignals(True)
            self.studio_action.setChecked(bool(active))
            self.studio_action.blockSignals(blocked)

    def _ensure_studio_host(self):
        if self.studio_workspace is None and self.studio_dock is None:
            from .infrastructure.dependency_manager import check_all_dependencies
            # These packages are imported while constructing the Studio, not merely during modelling.
            results = check_all_dependencies(["numpy", "rasterio", "pyproj", "shapely", "requests", "urllib3", "affine", "defusedxml"], verify_import=True, verify_binary=False)
            issues = find_dependency_issues(results)
            if issues:
                self._on_studio_workspace_state(False)
                self.show_dependencies_dialog(results=results)
                return None
        try:
            return self._create_studio_host()
        except (ImportError, OSError) as exc:
            self._on_studio_workspace_state(False)
            QMessageBox.warning(self.iface.mainWindow() if self.iface else None, "Bathymetrix-AI Studio", "Studio could not load a required library.\n" + str(exc) + "\nOpen Plugins > Bathymetrix-AI > Check libraries.")
            return None

    def _create_studio_host(self):
        from .qgis_interface.studio.storage_setup import ensure_storage_location
        parent = self.iface.mainWindow() if self.iface else None
        if not ensure_storage_location(parent):
            self._on_studio_workspace_state(False)
            return None
        from .qgis_interface.studio.qt_compat import QMainWindow
        from .qgis_interface.studio.studio_dock import (
            BathymetrixStudioDock,
            BathymetrixStudioWorkspaceManager,
        )

        parent_win = self.iface.mainWindow() if self.iface else None
        if isinstance(parent_win, QMainWindow):
            if self.studio_workspace is None:
                self.studio_workspace = BathymetrixStudioWorkspaceManager(
                    parent_win,
                    iface=self.iface,
                    on_state_changed=self._on_studio_workspace_state,
                )
            return self.studio_workspace

        if self.studio_dock is None:
            from qgis.PyQt.QtCore import Qt
            self.studio_dock = BathymetrixStudioDock(parent=parent_win)
            if self.iface:
                area_enum = getattr(Qt, "DockWidgetArea", Qt)
                right_area = getattr(area_enum, "RightDockWidgetArea", None)
                if right_area is not None:
                    self.iface.addDockWidget(right_area, self.studio_dock)
                elif hasattr(self.iface, "mainWindow") and self.iface.mainWindow():
                    self.iface.mainWindow().addDockWidget(right_area, self.studio_dock)
        return self.studio_dock

    def toggle_studio(self, checked: bool = False):
        """Toggle Bathymetrix-AI Studio workspace on/off."""
        host = self._ensure_studio_host()
        if host is None:
            return None
        if hasattr(host, "activate") and hasattr(host, "deactivate"):
            if host.is_active:
                host.deactivate()
            else:
                host.activate()
            return host
        return self.open_studio()

    def open_studio(self):
        """Activate and show the single shared Bathymetrix-AI Studio workspace/dock."""
        host = self._ensure_studio_host()
        if host is None:
            return None
        if hasattr(host, "activate"):
            host.activate()
            return host
        self.studio_dock.show()
        self.studio_dock.raise_()
        self.studio_dock.activateWindow()
        self._on_studio_workspace_state(True)
        return self.studio_dock

    def reset_studio_layout(self):
        """Restore default Studio dock & central arrangement without resetting project/jobs."""
        host = self._ensure_studio_host()
        if host is None:
            return None
        if hasattr(host, "reset_layout"):
            host.reset_layout()
        else:
            self.open_studio()

    def unload(self):
        try:
            from .authentication import shutdown_auth_manager
            shutdown_auth_manager()
        except Exception:
            pass
        if self.s2_dialog is not None:
            try:
                self.s2_dialog.close()
            except Exception:
                pass
            self.s2_dialog = None
        if self.s2_action is not None and self.iface:
            self.iface.removePluginMenu("Bathymetrix-AI", self.s2_action)
            self.iface.removeToolBarIcon(self.s2_action)
        self.s2_action = None
        if self.studio_action is not None and self.iface:
            self.iface.removePluginMenu("Bathymetrix-AI", self.studio_action)
            self.iface.removeToolBarIcon(self.studio_action)
        self.studio_action = None
        if self.studio_reset_action is not None and self.iface:
            self.iface.removePluginMenu("Bathymetrix-AI", self.studio_reset_action)
        self.studio_reset_action = None
        if self.libraries_action is not None and self.iface:
            self.iface.removePluginMenu("Bathymetrix-AI", self.libraries_action)
        self.libraries_action = None
        if self.studio_workspace is not None:
            try:
                self.studio_workspace.shutdown_for_unload()
            except Exception:
                pass
            self.studio_workspace = None
        if self.studio_dock is not None:
            try:
                self.studio_dock.shutdown_for_unload()
                if self.iface and hasattr(self.iface, "removeDockWidget"):
                    self.iface.removeDockWidget(self.studio_dock)
                self.studio_dock.deleteLater()
            except Exception:
                pass
            self.studio_dock = None
        if self.provider is not None:
            try:
                QgsApplication.processingRegistry().removeProvider(self.provider)
            except Exception:
                pass
            self.provider = None
