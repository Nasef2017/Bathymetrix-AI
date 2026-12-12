"""Choose persistent storage before creating the first Studio workspace."""
import os
from pathlib import Path
from .qt_compat import QFileDialog,QMessageBox
from ...core.studio_adapters import runtime_paths


def ensure_storage_location(parent=None):
    # Explicit launch overrides also keep automated/offscreen runs isolated.
    if any(os.environ.get(key) for key in ('BATHYMETRIX_STUDIO_ROOT','BATHYMETRIX_STUDIO_CACHE')):
        return True
    from qgis.PyQt.QtCore import QSettings
    selected = QSettings().value('BathymetrixAI/Studio/cache_storage', '')
    if selected:
        try:
            target=Path(str(selected))
            target.mkdir(parents=True,exist_ok=True)
            import tempfile
            with tempfile.TemporaryFile(dir=target):
                pass
            return True
        except OSError:
            QMessageBox.warning(parent,'Storage unavailable','The saved storage folder is unavailable or read-only. Choose another folder.')
    initial=runtime_paths.project_storage()
    if not initial.is_dir():initial=Path.home()/'Documents'
    while True:
        folder=QFileDialog.getExistingDirectory(parent,'Choose Bathymetrix-AI storage and cache folder — saved for next time',str(initial))
        if not folder:
            return False
        try:
            runtime_paths.set_storage_location(folder)
            return True
        except (OSError,ValueError) as error:
            QMessageBox.warning(parent,'Could not use this folder',str(error))
