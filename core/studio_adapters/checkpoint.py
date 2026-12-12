# -*- coding: utf-8 -*-
"""Studio checkpoint & pause compatibility bridged onto core.execution_control."""

import hashlib
import json
import os
import zipfile
import re
from .safe_checkpoint import encode, read_archive, MAX_BYTES
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Optional

if __package__ and "." in __package__:
    from ..execution_control import (
        CheckpointStore,
        ExecutionController,
        ExecutionPaused,
    )
else:
    from core.execution_control import (
        CheckpointStore,
        ExecutionController,
        ExecutionPaused,
    )

Paused = ExecutionPaused

_THREAD_STATE = threading.local()


def digest(value: Any) -> str:
    return CheckpointStore.compute_signature(value)


def current() -> Optional["Checkpoints"]:
    return getattr(_THREAD_STATE, "checkpoints", None)


@contextmanager
def activate_checkpoints(store: Optional["Checkpoints"]):
    prev = getattr(_THREAD_STATE, "checkpoints", None)
    _THREAD_STATE.checkpoints = store
    try:
        yield store
    finally:
        _THREAD_STATE.checkpoints = prev


class Checkpoints:
    """Atomic unit memoization backed by CheckpointStore directory."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.scope = ""

    def key(self, kind: str, value: Any) -> str:
        raw = json.dumps({"scope": self.scope, "kind": kind, "value": value}, sort_keys=True, default=str)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def _path(self, key):
        if not isinstance(key, str) or not re.fullmatch(r"[0-9a-f]{64}", key):
            raise ValueError("Invalid checkpoint key")
        return self.folder / f"{key}.bcp.zip"

    def load(self, key: str) -> Any:
        path = self._path(key)
        if not path.is_file():
            return None  # Legacy pickle files are never opened.
        try:
            meta, result = read_archive(path, key, self.scope)
            for item in meta.get('outputs', []):
                output = Path(item['path'])
                if not output.is_file() or output.stat().st_size != item['size']:
                    return None
                with output.open('rb') as stream:
                    if hashlib.file_digest(stream, 'sha256').hexdigest() != item['sha256']:
                        return None
            return result
        except Exception:
            return None  # Corrupt/unsupported data is recomputed, never unpickled.

    def save(self, key: str, result: Any, *, required_paths=()):
        path = self._path(key)
        temp = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
        try:
            outputs = []
            for value in required_paths:
                output = Path(value).resolve()
                with output.open('rb') as stream:
                    sha = hashlib.file_digest(stream, 'sha256').hexdigest()
                outputs.append(dict(path=str(output), size=output.stat().st_size, sha256=sha))
            with zipfile.ZipFile(temp, 'w', compression=zipfile.ZIP_STORED) as archive:
                try:
                    node = encode(result, archive)
                except ValueError:
                    # Estimators and custom objects must be refitted after restart.
                    path.unlink(missing_ok=True)
                    return result
                meta = dict(schema='bathymetrix.data-checkpoint.v1', key=key,
                            scope=self.scope, outputs=outputs, result=node)
                archive.writestr('checkpoint.json', json.dumps(meta))
            if temp.stat().st_size > MAX_BYTES:
                path.unlink(missing_ok=True)
                return result
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)
        return result

    def memo(self, kind: str, value: Any, fn: Callable[[], Any]):
        k = self.key(kind, value)
        existing = self.load(k)
        if existing is not None:
            return existing
        res = fn()
        return self.save(k, res)


class PhaseObserver:
    """Thread-safe observer emitting JSONL phase events and cooperative pause checks."""

    def __init__(self, controller: Optional[ExecutionController] = None, emit_fn: Optional[Callable[[dict], None]] = None):
        self._controller = controller
        self._emit_fn = emit_fn
        self._stage_starts = {}

    def emit(self, event: dict) -> None:
        if self._emit_fn is not None:
            self._emit_fn(dict(event))

    def checkpoint(self, unit_name: str = "Studio operation") -> None:
        if self._controller is not None:
            self._controller.checkpoint(unit_name)

    def start_stage(self, image_id: str, stage: str) -> None:
        self._stage_starts[(image_id, stage)] = time.perf_counter()

    def end_stage(self, image_id: str, stage: str) -> None:
        t0 = self._stage_starts.pop((image_id, stage), None)
        if t0 is not None:
            self.emit({"image_id": image_id, "phase": "phase_timing", "stage": stage, "duration_seconds": time.perf_counter() - t0})
