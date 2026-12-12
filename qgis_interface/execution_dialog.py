# -*- coding: utf-8 -*-
"""
qgis_interface/execution_dialog.py

Shared Processing Toolbox AlgorithmDialog extension providing real cooperative
Pause, Resume, and Cancel execution control backed by core.execution_control.
"""

import os
from typing import Any, Dict, Optional

try:
    from qgis.core import QgsApplication
    from qgis.PyQt.QtCore import pyqtSignal
    from qgis.PyQt.QtWidgets import (
        QDialogButtonBox,
        QFrame,
        QHBoxLayout,
        QLabel,
        QPushButton,
        QVBoxLayout,
    )
    from processing.gui.AlgorithmDialog import AlgorithmDialog
    _QGIS_GUI_AVAILABLE = True
except Exception:
    _QGIS_GUI_AVAILABLE = False
    AlgorithmDialog = object  # type: ignore

try:
    from Bathymetrix_AI.core.execution_control import (
        CheckpointStore,
        ControllableFeedback,
        ExecutionController,
        ExecutionSnapshot,
        ExecutionState,
    )
except (ImportError, ValueError):
    from core.execution_control import (
        CheckpointStore,
        ControllableFeedback,
        ExecutionController,
        ExecutionSnapshot,
        ExecutionState,
    )


def _button_role_action():
    role_enum = getattr(QDialogButtonBox, "ButtonRole", QDialogButtonBox)
    return getattr(role_enum, "ActionRole")


_STATE_STYLE: Dict[ExecutionState, tuple] = {
    ExecutionState.IDLE: ("Ready", "#334155", "#f1f5f9", "#cbd5e1"),
    ExecutionState.RUNNING: ("Running", "#0369a1", "#e0f2fe", "#7dd3fc"),
    ExecutionState.PAUSE_REQUESTED: ("Pause Requested", "#92400e", "#fef3c7", "#fcd34d"),
    ExecutionState.PAUSED: ("Paused", "#92400e", "#fef9c3", "#facc15"),
    ExecutionState.RESUMING: ("Resuming", "#0369a1", "#e0f2fe", "#7dd34d"),
    ExecutionState.CANCELLATION_REQUESTED: ("Cancelling", "#991b1b", "#fee2e2", "#fca5a5"),
    ExecutionState.CANCELLED: ("Cancelled", "#991b1b", "#fee2e2", "#fca5a5"),
    ExecutionState.INTERRUPTED: ("Interrupted", "#92400e", "#fef3c7", "#fcd34d"),
    ExecutionState.COMPLETED: ("Completed", "#065f46", "#d1fae5", "#6ee7b7"),
    ExecutionState.FAILED: ("Failed", "#991b1b", "#fee2e2", "#fca5a5"),
}


if _QGIS_GUI_AVAILABLE:

    class ControllableAlgorithmDialog(AlgorithmDialog):
        """
        Subclass of QGIS Processing AlgorithmDialog with real cooperative
        Pause, Resume, and Cancel controls connected to ExecutionController.
        """

        _snapshot_signal = pyqtSignal(object)

        def __init__(self, alg, in_place: bool = False, parent=None):
            alg_id = alg.id() if hasattr(alg, "id") else "bathymetrix_alg"
            alg_name = alg.displayName() if hasattr(alg, "displayName") else str(alg)
            self._controller = ExecutionController(
                operation_id=str(alg_id).replace(":", "_"),
                operation_name=str(alg_name),
                wait_on_pause=True,
            )
            self._btn_pause: Optional[QPushButton] = None
            self._btn_resume: Optional[QPushButton] = None
            self._status_bar: Optional[QFrame] = None
            self._status_badge: Optional[QLabel] = None
            self._status_detail: Optional[QLabel] = None
            self._run_in_flight = False
            self._task_started = False

            super().__init__(alg, in_place, parent)

            self._snapshot_signal.connect(self._apply_snapshot)
            self._controller.subscribe(self._on_controller_snapshot)
            self._setup_execution_controls()
            self._apply_snapshot(self._controller.snapshot())

        def _on_controller_snapshot(self, state: ExecutionState, activity: str, info: Dict[str, Any]) -> None:
            try:
                snap = self._controller.snapshot()
                msg = (info or {}).get("message") or activity or snap.message or state.value
                snap.message = msg
                self._snapshot_signal.emit(snap)
            except RuntimeError:
                pass

        def _setup_execution_controls(self) -> None:
            box = self.buttonBox() if hasattr(self, "buttonBox") else None
            if box is not None:
                self._btn_pause = QPushButton(self.tr("Pause"), self)
                self._btn_pause.setToolTip(
                    self.tr("Request a clean pause at the next safe execution checkpoint")
                )
                self._btn_pause.clicked.connect(self._on_pause_clicked)

                self._btn_resume = QPushButton(self.tr("Resume"), self)
                self._btn_resume.setToolTip(self.tr("Resume a paused execution"))
                self._btn_resume.clicked.connect(self._on_resume_clicked)

                role = _button_role_action()
                box.addButton(self._btn_pause, role)
                box.addButton(self._btn_resume, role)

            self._status_bar = QFrame(self)
            self._status_bar.setObjectName("bathymetrixExecutionStatusBar")
            bar_lay = QHBoxLayout(self._status_bar)
            bar_lay.setContentsMargins(8, 4, 8, 4)
            bar_lay.setSpacing(8)

            self._status_badge = QLabel(self.tr("Ready"), self._status_bar)
            self._status_badge.setStyleSheet(
                "font-weight: 700; padding: 2px 8px; border-radius: 9px; "
                "font-size: 11px; color: #334155; background: #f1f5f9; border: 1px solid #cbd5e1;"
            )
            self._status_detail = QLabel(
                self.tr("Cooperative checkpoint control ready."), self._status_bar
            )
            self._status_detail.setWordWrap(True)
            self._status_detail.setStyleSheet("font-size: 11px; color: #475569;")

            bar_lay.addWidget(self._status_badge, 0)
            bar_lay.addWidget(self._status_detail, 1)

            dlg_lay = self.layout()
            if dlg_lay is not None:
                if hasattr(dlg_lay, "insertWidget") and box is not None:
                    idx = dlg_lay.indexOf(box)
                    if idx >= 0:
                        dlg_lay.insertWidget(idx, self._status_bar)
                    else:
                        dlg_lay.addWidget(self._status_bar)
                else:
                    dlg_lay.addWidget(self._status_bar)

        def _apply_snapshot(self, snap: ExecutionSnapshot) -> None:
            if snap is None:
                return
            label, fg, bg, border = _STATE_STYLE.get(
                snap.state, ("Ready", "#334155", "#f1f5f9", "#cbd5e1")
            )
            if self._status_badge is not None:
                self._status_badge.setText(label)
                self._status_badge.setStyleSheet(
                    f"font-weight: 700; padding: 2px 8px; border-radius: 9px; "
                    f"font-size: 11px; color: {fg}; background: {bg}; border: 1px solid {border};"
                )
            if self._status_detail is not None:
                detail = snap.message or label
                if snap.state != ExecutionState.IDLE and (snap.active_seconds > 0 or snap.paused_seconds > 0):
                    detail = f"{detail} (active {snap.active_seconds:.1f}s | paused {snap.paused_seconds:.1f}s)"
                self._status_detail.setText(detail)

            if self._btn_pause is not None:
                self._btn_pause.setEnabled(snap.state == ExecutionState.RUNNING)
            if self._btn_resume is not None:
                self._btn_resume.setEnabled(snap.state == ExecutionState.PAUSED)

        def _on_pause_clicked(self) -> None:
            if not self._run_in_flight:
                return
            self._controller.request_pause()
            if getattr(self, "feedback", None) is not None:
                try:
                    self.feedback.pushInfo(self._controller.PAUSE_WAIT_MESSAGE)
                except Exception:
                    pass

        def _on_resume_clicked(self) -> None:
            if not self._run_in_flight:
                return
            self._controller.resume()
            if getattr(self, "feedback", None) is not None:
                try:
                    self.feedback.pushInfo("Resuming execution from checkpoint...")
                except Exception:
                    pass

        def createFeedback(self):
            native_fb = None
            try:
                native_fb = super().createFeedback()
            except Exception:
                native_fb = None
            return ControllableFeedback(inner=native_fb, controller=self._controller)

        def setCurrentTask(self, task):
            self._task_started = True
            return super().setCurrentTask(task)

        def _resolve_checkpoint_path(self) -> Optional[str]:
            try:
                params = self.createProcessingParameters()
            except Exception:
                return None
            if not isinstance(params, dict):
                return None
            for key in ("OUTPUT_FOLDER", "OUTPUT_DIR"):
                val = params.get(key)
                if isinstance(val, str) and val.strip():
                    op_id = self.algorithm().id().replace(":", "_") if self.algorithm() else "op"
                    return CheckpointStore.default_checkpoint_path(val.strip(), op_id)
            return None

        def runAlgorithm(self):
            cp_path = self._resolve_checkpoint_path()
            if cp_path:
                self._controller.set_checkpoint_path(cp_path)
            self._controller.start(
                activity=f"Running {self.algorithm().displayName() if self.algorithm() else 'algorithm'}",
                restore_if_matching=False,
            )
            self._run_in_flight = True
            self._task_started = False
            super().runAlgorithm()
            # If validation failed synchronously before starting async/sync execution, reset IDLE.
            if self._run_in_flight and not self._task_started:
                if self._controller.state == ExecutionState.RUNNING:
                    self._run_in_flight = False
                    self._controller.reset_idle("Ready")

        def blockAdditionalControlsWhileRunning(self):
            super().blockAdditionalControlsWhileRunning()
            self._apply_snapshot(self._controller.snapshot())

        def resetAdditionalGui(self):
            super().resetAdditionalGui()
            self._apply_snapshot(self._controller.snapshot())

        def finish(self, successful, result, context, feedback, in_place=False):
            self._run_in_flight = False
            self._task_started = False
            if self._controller.is_cancel_requested() or (feedback is not None and feedback.isCanceled()):
                self._controller.mark_cancelled("Cancelled by user.")
            elif successful:
                self._controller.mark_completed("Algorithm finished successfully.")
            else:
                self._controller.mark_failed("Algorithm did not complete successfully.")
            if not hasattr(self, "iterateParam"):
                self.iterateParam = None
            super().finish(successful, result, context, feedback, in_place=in_place)

        def _cleanup_controller(self):
            if self._controller.state in (
                ExecutionState.PAUSED,
                ExecutionState.PAUSE_REQUESTED,
            ):
                self._controller.request_cancel()
            self._controller.unsubscribe(self._on_controller_snapshot)

        def closeEvent(self, event):
            self._cleanup_controller()
            super().closeEvent(event)

        def reject(self):
            self._cleanup_controller()
            super().reject()

else:
    ControllableAlgorithmDialog = None  # type: ignore


def create_controllable_dialog(algorithm: Any, parent: Any = None):
    """Create a ControllableAlgorithmDialog when QGIS GUI is active, else None."""
    if not _QGIS_GUI_AVAILABLE or QgsApplication.instance() is None:
        return None
    try:
        return ControllableAlgorithmDialog(algorithm, False, parent)
    except Exception:
        return None
