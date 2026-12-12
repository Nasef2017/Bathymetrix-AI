# -*- coding: utf-8 -*-
"""
In-process Studio worker bridge running Stage 3, Stage 4, validation, reporting,
quality diagnostics, profile extraction, and In-situ intake cleanly inside QGIS
with ExecutionController cooperative Pause/Resume/Cancel support.
"""

import json
import uuid
from pathlib import Path

if __package__ and __package__.count(".") >= 2:
    from ...core.execution_control import ExecutionController, ExecutionPaused
    from ...core.studio_adapters import analysis, export_diagnostics, in_situ, spatial_correction, stage3_engine
else:
    from core.execution_control import ExecutionController, ExecutionPaused
    from core.studio_adapters import analysis, export_diagnostics, in_situ, spatial_correction, stage3_engine


def _resolve_controller(cancel, options):
    ctrl = options.get("controller") if isinstance(options, dict) else None
    if ctrl is not None:
        return ctrl
    return None


def _run_paused_or_cancelled(log, cancel, message: str, exc: BaseException):
    if isinstance(exc, ExecutionPaused):
        if log:
            log("Paused cleanly at safe checkpoint.")
        return {"paused": True, "cancelled": False}
    if cancel() or isinstance(exc, InterruptedError):
        if log and message:
            log(message)
        return {"cancelled": True, "paused": False}
    raise exc


def run_processing(project, root, log, cancel, options):
    """Unified Studio background task runner wired directly to Bathymetrix-AI core."""
    options = dict(options or {})
    project_path = Path(project)
    event_cb = options.get("event") or (lambda e: None)
    cancel_msg = options.get("cancel_message") or "Operation cancelled."
    controller = _resolve_controller(cancel, options)

    def _is_cancelled() -> bool:
        if controller is not None:
            try:
                controller.checkpoint("Studio worker")
            except ExecutionPaused:
                raise
            except InterruptedError:
                return True
        return bool(cancel())

    def _progress(e: dict) -> None:
        try:
            event_cb(e)
        except Exception:
            pass

    analysis_mode = options.get("analysis_mode")
    mode = options.get("mode")
    payload = options.get("payload") or {}

    try:
        if analysis_mode == "folder_index":
            from ...core.studio_adapters.folder_layout import write_guide
            if _is_cancelled():raise InterruptedError('Folder index cancelled')
            guide=write_guide(project_path,external_cache=payload.get('external_cache'),detailed=True)
            return dict(run=str(project_path),guide=str(guide),cancelled=False,paused=False)

        if analysis_mode == "insitu":
            folder = in_situ.normalize(
                project_path,
                payload["spec"],
                cancelled=_is_cancelled,
                progress=_progress,
            )
            return {"run": str(folder), "cancelled": False, "paused": False}

        if analysis_mode == "validation":
            folder = analysis.validate(
                project_path,
                payload["spec"],
                declared_independent=bool(payload.get("declared_independent", False)),
                cancelled=_is_cancelled,
                progress=_progress,
            )
            return {"run": str(folder), "cancelled": False, "paused": False}

        if analysis_mode == "processing_report":
            folder = analysis.processing_report(
                project_path,
                cancelled=_is_cancelled,
                progress=_progress,
            )
            return {"run": str(folder), "cancelled": False, "paused": False}

        if analysis_mode == "quality":
            folder = analysis.quality(
                project_path,
                point_rows=payload.get("point_rows") if "point_rows" in payload else payload.get("points"),
                reference_review=bool(payload.get("reference_review", False)),
                cancelled=_is_cancelled,
                progress=_progress,
            )
            return {"run": str(folder), "cancelled": False, "paused": False}

        if analysis_mode == "reference_review":
            folder = analysis.quality(
                project_path,
                point_rows=payload.get("points") or payload.get("point_rows") or [],
                reference_review=True,
                cancelled=_is_cancelled,
                progress=_progress,
            )
            return {"run": str(folder), "cancelled": False, "paused": False}

        if analysis_mode == "profile":
            res = analysis.sample_profile(
                project_path,
                payload,
                cancelled=_is_cancelled,
                progress=_progress,
            )
            if isinstance(res, dict):
                return {"run": res.get("run"), "result": res, "cancelled": False, "paused": False}
            return {"run": str(res), "cancelled": False, "paused": False}

        if analysis_mode == "export_diagnostics":
            folder = export_diagnostics.build(
                project_path,
                payload,
                cancelled=_is_cancelled,
                progress=_progress,
            )
            return {"run": str(folder), "cancelled": False, "paused": False}

        if mode == "correction":
            folder = spatial_correction.run(
                project_path,
                options["baseline"],
                options["controls"],
                mean_shift=bool(options.get("mean_shift", True)),
                spatial=bool(options.get("spatial", False)),
                review_identity=options["review_identity"],
                cancelled=_is_cancelled,
                progress=_progress,
            )
            return {"run": str(folder), "cancelled": False, "paused": False}

        # Default Stage 3 modeling & temporal aggregation
        run_dir = stage3_engine.run_saved_project(
            project_path / "project.json",
            use_osw=bool(options.get("use_osw", False)),
            use_water=bool(options.get("use_water", False)),
            median_size=int(options.get("median_size", 3)),
            slope_limit=float(options.get("slope_limit", 35.0)),
            refilter_from=options.get("refilter_from"),
            controller=controller,
            cancelled=_is_cancelled,
            progress=_progress,
        )
        return {"run": str(run_dir), "cancelled": False, "paused": False}

    except (ExecutionPaused, InterruptedError) as exc:
        return _run_paused_or_cancelled(log, cancel, cancel_msg, exc)
