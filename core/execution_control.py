# -*- coding: utf-8 -*-
"""
core/execution_control.py
Shared thread-safe cooperative Pause, Resume, Cancel, and Persistent
Checkpoint execution controller for both Bathymetrix-AI Processing Toolbox
algorithms and Bathymetrix-AI Studio workflows.

Design invariants:
- Never forcefully suspends threads or calls QThread.terminate().
- Preserves all existing scientific calculations, defaults, filenames, and logs.
- Stores persistent execution state separately and atomically via .tmp -> os.replace().
- Validates completed intermediate artifacts before allowing checkpoint reuse.
"""
from __future__ import annotations

import datetime
import enum
import hashlib
import json
import os
import threading
import time
import tempfile
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence

try:
    from qgis.core import QgsProcessingFeedback
except ImportError:
    QgsProcessingFeedback = None


class ExecutionState(str, enum.Enum):
    IDLE = "idle"
    RUNNING = "running"
    PAUSE_REQUESTED = "pause_requested"
    PAUSED = "paused"
    RESUMING = "resuming"
    CANCELLATION_REQUESTED = "cancellation_requested"
    CANCELLED = "cancelled"
    INTERRUPTED = "interrupted"
    COMPLETED = "completed"
    FAILED = "failed"


class ExecutionPaused(InterruptedError):
    """Raised when pause_and_exit (non-blocking pause) reaches a safe checkpoint."""


class ExecutionSnapshot:
    """Lightweight immutable snapshot for UI polling/signals."""

    def __init__(
        self,
        state: ExecutionState,
        message: str = "",
        last_checkpoint_unit: str = "",
        error_message: str = "",
        stage: str = "",
        active_seconds: float = 0.0,
        paused_seconds: float = 0.0,
        total_seconds: float = 0.0,
    ) -> None:
        self.state = state
        self.message = message
        self.last_checkpoint_unit = last_checkpoint_unit
        self.error_message = error_message
        self.stage = stage
        self.active_seconds = float(active_seconds)
        self.paused_seconds = float(paused_seconds)
        self.total_seconds = float(total_seconds)


class CheckpointStore:
    """Atomic JSON checkpoint store with output validation."""

    CHECKPOINT_DIRNAME = ".bathymetrix_checkpoints"
    _WRITE_LOCK = threading.RLock()

    @staticmethod
    def compute_signature(payload: Any) -> str:
        encoded = json.dumps(payload, sort_keys=True, default=str, ensure_ascii=True).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    @staticmethod
    def atomic_write_json(path: str, data: Dict[str, Any]) -> None:
        parent = os.path.dirname(os.path.abspath(path))
        if parent:
            os.makedirs(parent, exist_ok=True)
        # Windows cannot reliably replace the same target concurrently.
        with CheckpointStore._WRITE_LOCK:
            fd, tmp = tempfile.mkstemp(prefix=os.path.basename(path) + ".", suffix=".tmp", dir=parent)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    json.dump(data, handle, indent=2, default=str, ensure_ascii=False)
                os.replace(tmp, path)
            finally:
                if os.path.exists(tmp):
                    os.unlink(tmp)

    @staticmethod
    def read_json(path: str) -> Optional[Dict[str, Any]]:
        if not path or not os.path.isfile(path):
            return None
        try:
            with open(path, "r", encoding="utf-8") as handle:
                obj = json.load(handle)
            return obj if isinstance(obj, dict) else None
        except (OSError, ValueError):
            return None

    @staticmethod
    def validate_output_paths(paths: Iterable[str]) -> bool:
        for p in paths:
            if not p or not os.path.isfile(p) or os.path.getsize(p) <= 0:
                return False
        return True

    @classmethod
    def default_checkpoint_path(cls, output_folder: str, operation_id: str) -> str:
        safe_id = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in operation_id)
        return os.path.join(output_folder, cls.CHECKPOINT_DIRNAME, f"{safe_id}.checkpoint.json")


class ExecutionController:
    """
    Thread-safe cooperative execution controller supporting:
      - In-process Pause -> Resume (blocking worker safely on Condition at checkpoints)
      - Non-blocking clean-exit Pause -> ExecutionPaused (for Studio worker restarts)
      - Cancel during Running or Paused states
      - Atomic persistent checkpoints for post-restart recovery
    """

    PAUSE_WAIT_MESSAGE = (
        "Pause requested — waiting for the current operation to reach a safe checkpoint."
    )

    def __init__(
        self,
        operation_id: str = "operation",
        operation_name: str = "Bathymetrix-AI Operation",
        checkpoint_path: Optional[str] = None,
        wait_on_pause: bool = True,
    ) -> None:
        self.operation_id = str(operation_id)
        self.operation_name = str(operation_name)
        self.checkpoint_path = checkpoint_path
        self.wait_on_pause = bool(wait_on_pause)

        self._lock = threading.RLock()
        self._cond = threading.Condition(self._lock)
        self._state = ExecutionState.IDLE
        self._activity = ""
        self._error_message = ""
        self._last_checkpoint_unit = ""
        self._signature = ""
        self._completed_units: Dict[str, Dict[str, Any]] = {}
        self._metadata: Dict[str, Any] = {}
        self._listeners: List[Callable[[ExecutionState, str, Dict[str, Any]], None]] = []
        self._current_stage = ""
        self._active_started_mono: Optional[float] = None
        self._pause_started_mono: Optional[float] = None
        self._accumulated_active_s: float = 0.0
        self._accumulated_paused_s: float = 0.0

    def _flush_timing_locked(self, now: Optional[float] = None) -> None:
        now = time.monotonic() if now is None else now
        if self._active_started_mono is not None:
            self._accumulated_active_s += max(0.0, now - self._active_started_mono)
            self._active_started_mono = now if self._state in (
                ExecutionState.RUNNING,
                ExecutionState.PAUSE_REQUESTED,
                ExecutionState.RESUMING,
                ExecutionState.CANCELLATION_REQUESTED,
            ) else None
        if self._pause_started_mono is not None:
            self._accumulated_paused_s += max(0.0, now - self._pause_started_mono)
            self._pause_started_mono = now if self._state == ExecutionState.PAUSED else None

    def timing_summary(self) -> Dict[str, Any]:
        with self._lock:
            now = time.monotonic()
            active = self._accumulated_active_s
            paused = self._accumulated_paused_s
            if self._active_started_mono is not None:
                active += max(0.0, now - self._active_started_mono)
            if self._pause_started_mono is not None:
                paused += max(0.0, now - self._pause_started_mono)
            return {
                "active_seconds": active,
                "paused_seconds": paused,
                "total_seconds": active + paused,
                "stage": self._current_stage,
                "unit": self._last_checkpoint_unit,
            }

    def set_stage(self, stage: str, unit: str = "") -> None:
        with self._lock:
            self._current_stage = str(stage or "")
            if unit:
                self._last_checkpoint_unit = str(unit)
            st, act = self._state, self._activity
        self._emit(st, act, {"stage": self._current_stage, "unit": self._last_checkpoint_unit})

    @property
    def state(self) -> ExecutionState:
        with self._lock:
            return self._state

    @property
    def activity(self) -> str:
        with self._lock:
            return self._activity

    @property
    def last_checkpoint_unit(self) -> str:
        with self._lock:
            return self._last_checkpoint_unit

    @property
    def completed_units(self) -> Dict[str, Dict[str, Any]]:
        with self._lock:
            return dict(self._completed_units)

    def set_checkpoint_path(self, path: Optional[str]) -> None:
        with self._lock:
            self.checkpoint_path = path

    def snapshot(self) -> ExecutionSnapshot:
        with self._lock:
            now = time.monotonic()
            active = self._accumulated_active_s
            paused = self._accumulated_paused_s
            if self._active_started_mono is not None:
                active += max(0.0, now - self._active_started_mono)
            if self._pause_started_mono is not None:
                paused += max(0.0, now - self._pause_started_mono)
            return ExecutionSnapshot(
                state=self._state,
                message=self._activity,
                last_checkpoint_unit=self._last_checkpoint_unit,
                error_message=self._error_message,
                stage=self._current_stage,
                active_seconds=active,
                paused_seconds=paused,
                total_seconds=active + paused,
            )

    def reset_idle(self, activity: str = "Ready") -> None:
        with self._lock:
            self._state = ExecutionState.IDLE
            self._activity = str(activity)
            self._error_message = ""
            self._current_stage = ""
            self._last_checkpoint_unit = ""
            self._active_started_mono = None
            self._pause_started_mono = None
            self._accumulated_active_s = 0.0
            self._accumulated_paused_s = 0.0
        self._emit(ExecutionState.IDLE, str(activity), {})

    def subscribe(self, listener: Callable[[ExecutionState, str, Dict[str, Any]], None]) -> None:
        with self._lock:
            if listener not in self._listeners:
                self._listeners.append(listener)

    def unsubscribe(self, listener: Callable[[ExecutionState, str, Dict[str, Any]], None]) -> None:
        with self._lock:
            self._listeners = [l for l in self._listeners if l != listener]

    def _emit(self, state: ExecutionState, activity: str, info: Optional[Dict[str, Any]] = None) -> None:
        with self._lock:
            listeners = list(self._listeners)
        payload = dict(info or {})
        for cb in listeners:
            try:
                cb(state, activity, payload)
            except Exception:
                pass

    def snapshot_dict(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "schema": 1,
                "operation_id": self.operation_id,
                "operation_name": self.operation_name,
                "state": self._state.value,
                "activity": self._activity,
                "last_checkpoint_unit": self._last_checkpoint_unit,
                "signature": self._signature,
                "completed_units": dict(self._completed_units),
                "metadata": dict(self._metadata),
                "error_message": self._error_message,
                "updated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            }

    def persist_checkpoint(self, extra: Optional[Dict[str, Any]] = None) -> None:
        if not self.checkpoint_path:
            return
        with self._lock:
            snap = self.snapshot_dict()
        if extra:
            snap["metadata"] = {**snap.get("metadata", {}), **extra}
        CheckpointStore.atomic_write_json(self.checkpoint_path, snap)

    def load_resumable_state(self, signature: Optional[str] = None) -> Optional[Dict[str, Any]]:
        if not self.checkpoint_path:
            return None
        data = CheckpointStore.read_json(self.checkpoint_path)
        if not data:
            return None
        if data.get("state") not in (
            ExecutionState.PAUSED.value,
            ExecutionState.CANCELLED.value,
            ExecutionState.INTERRUPTED.value,
            ExecutionState.RUNNING.value,
        ):
            return None
        if signature is not None and data.get("signature") != signature:
            return None
        validated_units: Dict[str, Dict[str, Any]] = {}
        for uid, udata in (data.get("completed_units") or {}).items():
            req_paths = (udata or {}).get("outputs") or []
            if CheckpointStore.validate_output_paths(req_paths):
                validated_units[uid] = dict(udata)
        with self._lock:
            self._completed_units = validated_units
            self._last_checkpoint_unit = str(data.get("last_checkpoint_unit") or "")
        return data

    def start(
        self,
        activity: str = "",
        signature: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        restore_if_matching: bool = True,
    ) -> Optional[Dict[str, Any]]:
        # Each start is a new job unless explicitly restored from a matching file.
        with self._lock:
            self._completed_units = {}
            self._metadata = {}
            self._signature = ""
        restored = None
        if restore_if_matching:
            restored = self.load_resumable_state(signature=signature)
        with self._lock:
            self._signature = signature if signature is not None else str((restored or {}).get("signature") or "")
            if restored:
                self._metadata.update(restored.get("metadata") or {})
            if metadata:
                self._metadata.update(metadata)
            self._error_message = ""
            self._current_stage = ""
            self._last_checkpoint_unit = ""
            self._accumulated_active_s = 0.0
            self._accumulated_paused_s = 0.0
            self._pause_started_mono = None
            self._active_started_mono = time.monotonic()
            self._state = ExecutionState.RESUMING if restored else ExecutionState.RUNNING
            self._activity = activity or self.operation_name
            st, act = self._state, self._activity
        self._emit(st, act, {"restored": bool(restored)})
        if st == ExecutionState.RESUMING:
            with self._lock:
                self._state = ExecutionState.RUNNING
                st = self._state
            self._emit(st, act, {"resumed_from_disk": True})
        return restored

    def set_activity(self, activity: str) -> None:
        with self._lock:
            self._activity = str(activity)
            st = self._state
        self._emit(st, self._activity, {})

    def request_pause(self) -> bool:
        emit_pair = None
        with self._lock:
            if self._state in (ExecutionState.RUNNING, ExecutionState.RESUMING):
                self._state = ExecutionState.PAUSE_REQUESTED
                emit_pair = (self._state, self._activity or self.PAUSE_WAIT_MESSAGE)
        if emit_pair is not None:
            self._emit(emit_pair[0], emit_pair[1], {"message": self.PAUSE_WAIT_MESSAGE})
            return True
        return False

    def resume(self) -> bool:
        emit_pair = None
        with self._lock:
            if self._state in (ExecutionState.PAUSED, ExecutionState.PAUSE_REQUESTED):
                now = time.monotonic()
                if self._pause_started_mono is not None:
                    self._accumulated_paused_s += max(0.0, now - self._pause_started_mono)
                    self._pause_started_mono = None
                if self._active_started_mono is None:
                    self._active_started_mono = now
                if self._state == ExecutionState.PAUSE_REQUESTED:
                    self._state = ExecutionState.RUNNING
                else:
                    self._state = ExecutionState.RESUMING
                self._cond.notify_all()
                emit_pair = (self._state, self._activity)
        if emit_pair is not None:
            self._emit(emit_pair[0], emit_pair[1], {})
            return True
        return False

    def request_cancel(self) -> bool:
        emit_pair = None
        with self._lock:
            if self._state not in (
                ExecutionState.IDLE,
                ExecutionState.CANCELLED,
                ExecutionState.COMPLETED,
                ExecutionState.FAILED,
            ):
                self._state = ExecutionState.CANCELLATION_REQUESTED
                self._cond.notify_all()
                emit_pair = (self._state, self._activity)
        if emit_pair is not None:
            self._emit(emit_pair[0], emit_pair[1], {})
            return True
        return False

    def is_cancel_requested(self) -> bool:
        with self._lock:
            return self._state in (
                ExecutionState.CANCELLATION_REQUESTED,
                ExecutionState.CANCELLED,
            )

    def is_pause_requested(self) -> bool:
        with self._lock:
            return self._state in (ExecutionState.PAUSE_REQUESTED, ExecutionState.PAUSED)

    def is_unit_completed(self, unit_id: str, required_paths: Sequence[str] = ()) -> bool:
        with self._lock:
            entry = self._completed_units.get(unit_id)
        if not entry:
            return False
        check_paths = list(required_paths) if required_paths else list(entry.get("outputs") or [])
        return CheckpointStore.validate_output_paths(check_paths)

    def mark_unit_completed(
        self,
        unit_id: str,
        outputs: Sequence[str] = (),
        extra: Optional[Dict[str, Any]] = None,
    ) -> None:
        clean_outputs = [str(p) for p in outputs if p]
        if clean_outputs and not CheckpointStore.validate_output_paths(clean_outputs):
            return
        with self._lock:
            self._completed_units[unit_id] = {
                "outputs": clean_outputs,
                "extra": dict(extra or {}),
                "completed_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            }
            self._last_checkpoint_unit = unit_id
        self.persist_checkpoint()

    def mark_completed(self, activity: str = "Completed") -> None:
        with self._lock:
            self._state = ExecutionState.COMPLETED
            self._flush_timing_locked()
            self._active_started_mono = None
            self._pause_started_mono = None
            self._activity = activity
        self.persist_checkpoint()
        self._emit(ExecutionState.COMPLETED, activity, {})

    def mark_failed(self, error_message: str) -> None:
        with self._lock:
            self._state = ExecutionState.FAILED
            self._flush_timing_locked()
            self._active_started_mono = None
            self._pause_started_mono = None
            self._error_message = str(error_message)
            self._activity = f"Failed: {error_message}"
        self.persist_checkpoint()
        self._emit(ExecutionState.FAILED, self._activity, {"error": str(error_message)})

    def mark_cancelled(self, activity: str = "Cancelled") -> None:
        with self._lock:
            self._state = ExecutionState.CANCELLED
            self._flush_timing_locked()
            self._active_started_mono = None
            self._pause_started_mono = None
            self._activity = activity
        self.persist_checkpoint()
        self._emit(ExecutionState.CANCELLED, activity, {})

    def mark_interrupted(self, activity: str = "Interrupted") -> None:
        with self._lock:
            self._state = ExecutionState.INTERRUPTED
            self._flush_timing_locked()
            self._active_started_mono = None
            self._pause_started_mono = None
            self._activity = activity
        self.persist_checkpoint()
        self._emit(ExecutionState.INTERRUPTED, activity, {})

    def checkpoint(
        self,
        unit_name: str,
        *,
        metadata: Optional[Dict[str, Any]] = None,
        save_state: Optional[Dict[str, Any]] = None,
        check_cancel_fn: Optional[Callable[[], bool]] = None,
    ) -> None:
        """
        Safe cooperative interruption point.
        Only transitions to PAUSED after execution actually stops at this checkpoint.
        """
        with self._lock:
            self._activity = str(unit_name)
            self._last_checkpoint_unit = str(unit_name)
            if metadata:
                self._metadata.update(metadata)

            ext_canceled = bool(check_cancel_fn and check_cancel_fn())
            if ext_canceled or self._state in (
                ExecutionState.CANCELLATION_REQUESTED,
                ExecutionState.CANCELLED,
            ):
                self._state = ExecutionState.CANCELLED
                self._flush_timing_locked()
                self._active_started_mono = None
                self._pause_started_mono = None
                self._activity = f"Cancelled at checkpoint: {unit_name}"
                self.persist_checkpoint(save_state)
                cancelled_act = self._activity
                raise_cancel = True
            else:
                raise_cancel = False

        if raise_cancel:
            self._emit(ExecutionState.CANCELLED, cancelled_act, {"unit": unit_name})
            raise InterruptedError(cancelled_act)

        entered_pause = False
        with self._lock:
            if self._state == ExecutionState.PAUSE_REQUESTED:
                now = time.monotonic()
                if self._active_started_mono is not None:
                    self._accumulated_active_s += max(0.0, now - self._active_started_mono)
                    self._active_started_mono = None
                self._pause_started_mono = now
                self._state = ExecutionState.PAUSED
                self._activity = f"Paused at checkpoint: {unit_name}"
                if save_state:
                    self._metadata["saved_state"] = save_state
                self.persist_checkpoint(save_state)
                entered_pause = True
                paused_act = self._activity

        if entered_pause:
            self._emit(ExecutionState.PAUSED, paused_act, {"unit": unit_name})
            if not self.wait_on_pause:
                raise ExecutionPaused(paused_act)

            while True:
                ext_canceled = bool(check_cancel_fn and check_cancel_fn())
                with self._lock:
                    if ext_canceled or self._state in (
                        ExecutionState.CANCELLATION_REQUESTED,
                        ExecutionState.CANCELLED,
                    ):
                        now = time.monotonic()
                        if self._pause_started_mono is not None:
                            self._accumulated_paused_s += max(0.0, now - self._pause_started_mono)
                            self._pause_started_mono = None
                        self._state = ExecutionState.CANCELLED
                        self._activity = f"Cancelled while paused: {unit_name}"
                        self.persist_checkpoint(save_state)
                        act_out = self._activity
                        action = "cancel"
                        break
                    if self._state in (ExecutionState.RESUMING, ExecutionState.RUNNING):
                        now = time.monotonic()
                        if self._pause_started_mono is not None:
                            self._accumulated_paused_s += max(0.0, now - self._pause_started_mono)
                            self._pause_started_mono = None
                        if self._active_started_mono is None:
                            self._active_started_mono = now
                        self._state = ExecutionState.RUNNING
                        self._activity = f"Resuming: {unit_name}"
                        self.persist_checkpoint(save_state)
                        act_out = self._activity
                        action = "resume"
                        break
                    self._cond.wait(timeout=0.25)

            if action == "cancel":
                self._emit(ExecutionState.CANCELLED, act_out, {"unit": unit_name})
                raise InterruptedError(act_out)
            self._emit(ExecutionState.RUNNING, act_out, {"unit": unit_name})


_BaseFeedback = QgsProcessingFeedback if QgsProcessingFeedback is not None else object


class ControllableFeedback(_BaseFeedback):
    """
    Backward-compatible QgsProcessingFeedback proxy carrying an ExecutionController
    without modifying QgsProcessingAlgorithm signatures or headless execution paths.
    """

    def __init__(
        self,
        inner: Optional[Any] = None,
        controller: Optional[ExecutionController] = None,
    ) -> None:
        if QgsProcessingFeedback is not None:
            super().__init__()
        self.original = inner
        self.controller = controller or ExecutionController()
        self._last_pause_notice = False
        if QgsProcessingFeedback is not None and hasattr(self, "canceled"):
            try:
                self.canceled.connect(self.controller.request_cancel)
            except Exception:
                pass

    def cancel(self) -> None:
        self.controller.request_cancel()
        if self.original and hasattr(self.original, "cancel"):
            try:
                self.original.cancel()
            except Exception:
                pass
        if QgsProcessingFeedback is not None:
            try:
                super().cancel()
            except Exception:
                pass

    def pushInfo(self, info: str) -> None:
        if QgsProcessingFeedback is not None:
            super().pushInfo(info)
        if self.original and hasattr(self.original, "pushInfo"):
            self.original.pushInfo(info)

    def pushWarning(self, warning: str) -> None:
        if QgsProcessingFeedback is not None:
            super().pushWarning(warning)
        if self.original and hasattr(self.original, "pushWarning"):
            self.original.pushWarning(warning)

    def reportError(self, error: str, fatalError: bool = False) -> None:
        if QgsProcessingFeedback is not None:
            super().reportError(error, fatalError)
        if self.original and hasattr(self.original, "reportError"):
            try:
                self.original.reportError(error, fatalError)
            except TypeError:
                self.original.reportError(error)

    def pushDebugInfo(self, info: str) -> None:
        if QgsProcessingFeedback is not None:
            super().pushDebugInfo(info)
        if self.original and hasattr(self.original, "pushDebugInfo"):
            self.original.pushDebugInfo(info)

    def pushCommandInfo(self, info: str) -> None:
        if QgsProcessingFeedback is not None:
            super().pushCommandInfo(info)
        if self.original and hasattr(self.original, "pushCommandInfo"):
            self.original.pushCommandInfo(info)

    def setProgress(self, progress: float) -> None:
        if QgsProcessingFeedback is not None:
            super().setProgress(progress)
        if self.original and hasattr(self.original, "setProgress"):
            self.original.setProgress(progress)

    def setProgressText(self, text: str) -> None:
        self.controller.set_activity(text)
        if QgsProcessingFeedback is not None:
            super().setProgressText(text)
        if self.original and hasattr(self.original, "setProgressText"):
            self.original.setProgressText(text)

    def isCanceled(self) -> bool:
        if self.controller.is_cancel_requested():
            return True
        if self.original and hasattr(self.original, "isCanceled"):
            if self.original.isCanceled():
                self.controller.request_cancel()
                return True
        return False

    def check_checkpoint(
        self,
        unit_name: str,
        *,
        metadata: Optional[Dict[str, Any]] = None,
        save_state: Optional[Dict[str, Any]] = None,
    ) -> None:
        inner_cancel = (
            (lambda: bool(self.original.isCanceled()))
            if (self.original and hasattr(self.original, "isCanceled"))
            else None
        )
        if self.controller.state == ExecutionState.PAUSE_REQUESTED and not self._last_pause_notice:
            self._last_pause_notice = True
            self.pushInfo(ExecutionController.PAUSE_WAIT_MESSAGE)
        elif self.controller.state == ExecutionState.RUNNING:
            self._last_pause_notice = False
        self.controller.checkpoint(
            unit_name,
            metadata=metadata,
            save_state=save_state,
            check_cancel_fn=inner_cancel,
        )


def get_execution_controller(feedback: Optional[Any]) -> Optional[ExecutionController]:
    """Traverse LoggingFeedback / ControllableFeedback wrappers to find an ExecutionController."""
    if isinstance(feedback, ExecutionController):
        return feedback
    seen = set()
    cur = feedback
    while cur is not None and id(cur) not in seen:
        seen.add(id(cur))
        ctrl = getattr(cur, "controller", None)
        if isinstance(ctrl, ExecutionController):
            return ctrl
        cur = (
            getattr(cur, "original", None)
            or getattr(cur, "_inner", None)
            or getattr(cur, "inner", None)
            or getattr(cur, "feedback", None)
        )
    return None


def check_execution_checkpoint(
    feedback: Optional[Any],
    unit_name: str,
    *,
    metadata: Optional[Dict[str, Any]] = None,
    save_state: Optional[Dict[str, Any]] = None,
) -> None:
    """
    Safe helper invoked at cooperative loop boundaries in existing Bathymetrix-AI
    scientific modules. No-op unless an ExecutionController or cancelled feedback is attached.
    """
    if feedback is None:
        return
    ctrl = get_execution_controller(feedback)
    if ctrl is not None:
        if ctrl.state == ExecutionState.PAUSE_REQUESTED and hasattr(feedback, "pushInfo"):
            feedback.pushInfo(ExecutionController.PAUSE_WAIT_MESSAGE)
        inner_cancel = lambda: bool(hasattr(feedback, "isCanceled") and feedback.isCanceled())
        ctrl.checkpoint(
            unit_name,
            metadata=metadata,
            save_state=save_state,
            check_cancel_fn=inner_cancel,
        )
    elif hasattr(feedback, "isCanceled") and feedback.isCanceled():
        raise InterruptedError(f"Operation cancelled at checkpoint: {unit_name}")
