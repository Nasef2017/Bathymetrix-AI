# -*- coding: utf-8 -*-
"""Bathymetrix-AI QGIS Plugin Lifecycle, Provider Registration & Dependency Integration."""
import os

from qgis.core import QgsApplication
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QMessageBox

try:
    from qgis.PyQt.QtGui import QAction
except ImportError:
    from qgis.PyQt.QtWidgets import QAction

from .infrastructure.dependency_manager import (
    DependencyCategory,
    DependencyStatus,
    check_all_dependencies,
    check_startup_dependencies,
    format_diagnostic_report,
    generate_install_instructions,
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

        from .qgis_interface.provider import SdbProvider
        self.provider = SdbProvider()
        QgsApplication.processingRegistry().addProvider(self.provider)
        self.dependencies_met = True

        # Register Satellite Imagery Downloader Menu & Toolbar Action
        self.s2_action = QAction(
            QIcon(os.path.join(os.path.dirname(__file__), "icon.png")),
            "Satellite Imagery Downloader (Sentinel-2A & Landsat-8/9)",
            self.iface.mainWindow() if self.iface else None,
        )
        self.s2_action.triggered.connect(self.open_sentinel2_downloader)
        if self.iface:
            self.iface.addPluginToMenu("Bathymetrix-AI", self.s2_action)
            self.iface.addToolBarIcon(self.s2_action)

    def open_sentinel2_downloader(self):
        from .qgis_interface.sentinel2_downloader_dialog import Sentinel2DownloaderDialog
        if self.s2_dialog is None:
            self.s2_dialog = Sentinel2DownloaderDialog(
                self.iface, self.iface.mainWindow() if self.iface else None
            )
        self.s2_dialog.show()
        self.s2_dialog.raise_()
        self.s2_dialog.activateWindow()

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
        if self.provider is not None:
            try:
                QgsApplication.processingRegistry().removeProvider(self.provider)
            except Exception:
                pass
            self.provider = None
