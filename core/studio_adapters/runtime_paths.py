# -*- coding: utf-8 -*-
"""QGIS-native workspace, cache, and runtime path resolution for Bathymetrix-AI Studio."""

import os
import sys
import hashlib
import datetime
import uuid
import json
from pathlib import Path

PHASE_NAMES = ('Phase_01_Preprocessing', 'Phase_02_Filtering',
               'Phase_03_Initial_Modeling', 'Phase_04_Adaptive_Refinement',
               'Phase_05_Scientific_Validation')
LAYOUT_MARKER = 'project_layout.json'
LAYOUT_PATHS = {
    'Materials/Water_Clarity': PHASE_NAMES[0] + '/Water_Clarity',
    'Materials/Imagery/Monthly_Composites': PHASE_NAMES[0] + '/Monthly_Composites',
    'Materials/Imagery/Imported_Composites': PHASE_NAMES[0] + '/Imported_Composites',
    'Materials': '00_Materials',
    'derived/water': PHASE_NAMES[0] + '/Water_Mask',
    'derived/osw': PHASE_NAMES[0] + '/OSW',
    'derived/profiles': PHASE_NAMES[4] + '/Profiles',
    'derived/view-cache': '99_Cache/view-cache',
    'Aggregated_Results/Phase_04_Adaptive_Refinement': PHASE_NAMES[3],
    'Aggregated_Results/Phase_05_Scientific_Validation': PHASE_NAMES[4],
    'Aggregated_Results': PHASE_NAMES[2] + '/Aggregated_Results',
    'cache': '99_Cache',
}


def layout_version(project) -> int:
    """Existing unmarked projects stay in place; empty/new projects use layout 2."""
    root = Path(project)
    marker = root / LAYOUT_MARKER
    if marker.is_file():
        data = json.loads(marker.read_text(encoding='utf-8'))
        if data != {'schema': 'bathymetrix.project-layout', 'version': 2}:
            raise ValueError('Unsupported project folder layout')
        return 2
    if (root / 'project.json').exists() or any((root / p).exists() for p in ('Materials', 'derived', 'cache', 'Aggregated_Results')) or any(root.glob('Scene_*')):
        return 1
    return 2


def layout_relative(project, relative) -> Path:
    path = Path(relative)
    if path.is_absolute() or path.root or path.drive or '..' in path.parts:
        raise ValueError('Managed project paths must be relative and contained')
    value = path.as_posix()
    if layout_version(project) == 2:
        for old, new in sorted(LAYOUT_PATHS.items(), key=lambda pair: len(pair[0]), reverse=True):
            if value == old or value.startswith(old + '/'):
                return Path(new + value[len(old):])
    return path


def project_path(project, relative) -> Path:
    return Path(project) / layout_relative(project, relative)


def scene_phase_dir(project, scene_name, phase, *, output_root=None) -> Path:
    if phase not in PHASE_NAMES[:3] or not scene_name.startswith('Scene_') or Path(scene_name).name != scene_name:
        raise ValueError('Invalid scientific scene/phase directory')
    root = Path(output_root) if output_root is not None else Path(project)
    if layout_version(project) == 2:
        return root / phase / scene_name
    return root / scene_name / phase


def project_cache(project) -> Path:
    return project_path(project, 'cache')


def report_output_dir(folder) -> Path:
    """Only layout-2 Phase 05 routes report artifacts into its Reports folder."""
    path = Path(folder)
    if path.name == PHASE_NAMES[4] and (path.parent / LAYOUT_MARKER).is_file() and layout_version(path.parent) == 2:
        return path / 'Reports'
    return path


def artifact_output_dir(folder, kind) -> Path:
    path = Path(folder)
    if path.name == PHASE_NAMES[4] and (path.parent / LAYOUT_MARKER).is_file() and layout_version(path.parent) == 2:
        return path / ('Tables' if kind == 'table' else 'Figures')
    return path


def plugin_root() -> Path:
    return Path(__file__).resolve().parents[2]


def workspace() -> Path:
    env_root = os.environ.get("BATHYMETRIX_STUDIO_ROOT")
    if env_root:
        return Path(env_root)
    return Path.home() / "Documents" / "Bathymetrix-AI_Studio"


def scene_folder_name(item) -> str:
    """Compact directory identity; full scientific scene IDs stay in manifests."""
    return "s-" + hashlib.sha256(str(item['id']).encode('utf-8')).hexdigest()[:16]


def project_storage() -> Path:
    if not (os.environ.get('BATHYMETRIX_STUDIO_ROOT')):
        from qgis.PyQt.QtCore import QSettings
        selected = QSettings().value('BathymetrixAI/Studio/project_storage', '')
        if selected:
            return Path(str(selected))
    return workspace() / '10_User_Projects'


def new_project_path() -> Path:
    return project_storage() / ('p-' + datetime.datetime.now().strftime('%y%m%d-%H%M%S') + '-' + uuid.uuid4().hex[:4])


def set_project_storage(folder) -> None:
    from qgis.PyQt.QtCore import QSettings
    target = Path(folder).expanduser().resolve()
    if not target.is_dir():
        raise ValueError('Select an existing storage folder')
    QSettings().setValue('BathymetrixAI/Studio/project_storage', str(target))


def cache_root() -> Path:
    override = os.environ.get("BATHYMETRIX_STUDIO_CACHE")
    if override:
        p = Path(override)
        p.mkdir(parents=True, exist_ok=True)
        return p
    from qgis.PyQt.QtCore import QSettings
    selected = '' if (os.environ.get('BATHYMETRIX_STUDIO_ROOT')) else QSettings().value('BathymetrixAI/Studio/cache_storage', '')
    p = Path(str(selected)) if selected else project_storage() / 'cache'
    p.mkdir(parents=True, exist_ok=True)
    return p


def set_storage_location(folder) -> None:
    """Persist an explicitly chosen root after checking it is writable."""
    import tempfile
    from qgis.PyQt.QtCore import QSettings
    target = Path(folder).expanduser().resolve()
    if not target.is_dir():
        raise ValueError('Select an existing folder')
    cache = target / 'cache'
    cache.mkdir(exist_ok=True)
    with tempfile.TemporaryFile(dir=cache) as stream:
        stream.write(b'Bathymetrix storage check')
        stream.flush()
    settings = QSettings()
    settings.setValue('BathymetrixAI/Studio/project_storage', str(target))
    settings.setValue('BathymetrixAI/Studio/cache_storage', str(cache))
    settings.sync()
    if settings.status() != getattr(QSettings, 'Status', QSettings).NoError:
        raise OSError('Could not save the storage preference')


def export_allowed(path) -> bool:
    """Allow saving/exporting Studio projects and results to any valid user-writable location."""
    try:
        p = Path(path)
        return bool(str(p).strip())
    except Exception:
        return False


def _prefer_new_or_legacy(project, new_rel: str, *legacy_rels: str) -> Path:
    root = Path(project)
    target = project_path(root, new_rel)
    if target.exists():
        return target
    for rel in legacy_rels:
        cand = root / rel
        if cand.exists():
            return cand
    return target


def materials_dir(project) -> Path:
    return project_path(project, 'Materials')


def water_clarity_dir(project) -> Path:
    return _prefer_new_or_legacy(project, "Materials/Water_Clarity", "noaa")


def imagery_source_root(project) -> Path:
    return _prefer_new_or_legacy(project, "Materials/Imagery/Source_Scenes", "img", "imagery_roi")


def imagery_rgb_dir(project) -> Path:
    return _prefer_new_or_legacy(project, "Materials/Imagery/Monthly_Composites/RGB", "derived/rgb")


def imagery_spectral_dir(project) -> Path:
    return _prefer_new_or_legacy(project, "Materials/Imagery/Monthly_Composites/Spectral", "derived/spectral")


def imagery_imported_dir(project) -> Path:
    return _prefer_new_or_legacy(project, "Materials/Imagery/Imported_Composites", "derived/imported-composites")


def icesat_dir(project) -> Path:
    return _prefer_new_or_legacy(project, "Materials/ICESat-2", "icesat2")


def insitu_dir(project) -> Path:
    return _prefer_new_or_legacy(project, "Materials/InSitu", "derived/reference-points")


def accepted_selection_path(project, source_kind: str = None) -> Path:
    root = Path(project)
    if source_kind == "insitu":
        target = insitu_dir(root) / 'accepted-selection.json'
        if target.is_file():
            return target
    for rel in (
        "Materials/ICESat-2/accepted-selection.json",
        "Materials/InSitu/accepted-selection.json",
        "icesat2/accepted-selection.json",
    ):
        cand = project_path(root, rel)
        if cand.is_file():
            return cand
    base = insitu_dir(root) if source_kind == "insitu" else icesat_dir(root)
    return base / "accepted-selection.json"


def aggregated_results_dir(project) -> Path:
    return project_path(project, 'Aggregated_Results')


def phase4_results_dir(project) -> Path:
    return project_path(project, 'Aggregated_Results/Phase_04_Adaptive_Refinement')


def phase5_results_dir(project) -> Path:
    return project_path(project, 'Aggregated_Results/Phase_05_Scientific_Validation')


def is_insitu_path(project, path) -> bool:
    root = Path(project).resolve()
    p = Path(path).resolve()
    return any(p.is_relative_to(base.resolve()) for base in (insitu_dir(root), root / 'Materials/InSitu', root / 'derived/reference-points'))


def is_stage3_path(project, path) -> bool:
    root = Path(project).resolve()
    p = Path(path).resolve()
    if any(p.is_relative_to(base.resolve()) for base in (root / PHASE_NAMES[2], root / "Aggregated_Results", root / "derived/stage3")):
        return True
    try:
        rel = p.relative_to(root)
        return bool(rel.parts and rel.parts[0].startswith("Scene_"))
    except ValueError:
        return False


def is_stage4_path(project, path) -> bool:
    root = Path(project).resolve()
    p = Path(path).resolve()
    return any(p.is_relative_to(base.resolve()) for base in (root / PHASE_NAMES[3], root / 'Aggregated_Results/Phase_04_Adaptive_Refinement', root / 'derived/stage4'))


def is_validation_path(project, path) -> bool:
    root = Path(project).resolve()
    p = Path(path).resolve()
    return (
        p.is_relative_to((root / PHASE_NAMES[4]).resolve())
        or p.is_relative_to((root / "Aggregated_Results/Phase_05_Scientific_Validation").resolve())
        or p.is_relative_to((root / "derived/validation").resolve())
        or p.is_relative_to((root / "derived/export-diagnostics").resolve())
        or p.is_relative_to((root / "cache/export-diagnostics").resolve())
        or p.is_relative_to((root / "99_Cache/export-diagnostics").resolve())
    )


def is_analysis_path(project, path) -> bool:
    return is_stage3_path(project, path) or is_stage4_path(project, path) or is_validation_path(project, path) or any(Path(path).resolve().is_relative_to((Path(project).resolve() / name).resolve()) for name in ('derived', 'cache', '99_Cache'))
