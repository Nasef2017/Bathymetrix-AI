from .display_style import action_style
"""Human-readable quality and nonmodal monthly-Median review."""
import json,math
from pathlib import Path
from .qt_compat import Qt,Signal
from .qt_compat import QImage,QPixmap
from .qt_compat import QDialog,QVBoxLayout,QGridLayout,QWidget,QScrollArea,QCheckBox,QLabel,QPushButton,QTabWidget,QTableWidget,QTableWidgetItem,QTextEdit
from .ui_localization import InterfaceTabWidget as QTabWidget
from .median_display import title,thumbnail

def number(value,decimals=1):
    try:return f'{float(value):,.{decimals}f}' if math.isfinite(float(value)) else 'Unknown'
    except (TypeError,ValueError):return 'Unknown'

def uses_scl(record):
    settings=record.get('settings',{})
    return settings.get('scl_enabled',bool(settings.get('scl_excluded')))

def quality_rows(record):
    settings=record.get('settings',{})
    return [('Month',title(record)),('Source scenes',str(record.get('source_count','Unknown'))),('Monthly spectral bands',', '.join(record['spectral']['bands']) if record.get('spectral') else 'RGB preview only; use Complete all-band Medians locally'),('Valid RGB coverage',number(record.get('valid_coverage_percent'))+'%'),('Valid / study-area pixels',number(record.get('valid_pixels'),0)+' / '+number(record.get('roi_pixels'),0)),('Mean observations per study-area pixel',number(record.get('mean_observations_per_roi_pixel'),2)),('Pixel size',str(settings.get('resolution_m','Unknown'))+' m'),('Processing CRS','EPSG:'+str(settings.get('epsg','Unknown'))),('Data','RGB Surface Reflectance · Float32'),('Cloud/quality mask',('SCL On · classes '+', '.join(str(x) for x in settings.get('scl_excluded',[]))+' excluded') if uses_scl(record) else 'SCL Off · source NoData/polygon clipping only'),('Interpretation','RGB completeness and provenance; not depth accuracy')]

class MedianQualityDialog(QDialog):
    def __init__(self,record,parent=None):
        super().__init__(parent);self.setWindowTitle('Median quality · '+title(record));self.resize(780,620);layout=QVBoxLayout(self);tabs=QTabWidget();layout.addWidget(tabs)
        summary=QWidget();grid=QGridLayout(summary)
        for row,(key,value) in enumerate(quality_rows(record)):
            label=QLabel(key);text=QLabel(value);text.setTextFormat(Qt.PlainText);text.setWordWrap(True);text.setTextInteractionFlags(Qt.TextSelectableByMouse);grid.addWidget(label,row,0);grid.addWidget(text,row,1)
        warning=QLabel(record.get('warning','Source quality is not a scientific validation score.'));warning.setTextFormat(Qt.PlainText);warning.setWordWrap(True);grid.addWidget(warning,grid.rowCount(),0,1,2);tabs.addTab(summary,'Summary')
        rows=record.get('lineage',[]);table=QTableWidget(len(rows),4);table.setHorizontalHeaderLabels(['Acquired (UTC)','Provider','Scene ID','Scene cloud %'])
        for row,item in enumerate(rows):
            for col,value in enumerate([item.get('acquired','Unknown'),item.get('provider','Unknown'),item.get('id','Unknown'),number(item.get('scene_cloud_percent'),2)]):table.setItem(row,col,QTableWidgetItem(str(value)))
        table.setEditTriggers(QTableWidget.NoEditTriggers);table.resizeColumnsToContents();tabs.addTab(table,'Sources')
        technical=QTextEdit();technical.setReadOnly(True);technical.setPlainText(json.dumps(record,ensure_ascii=False,indent=2));tabs.addTab(technical,'Technical details')
        close=QPushButton('Close');close.clicked.connect(self.close);layout.addWidget(close)

class MedianReviewDialog(QDialog):
    previewRequested=Signal(object)
    selectionAccepted=Signal(object)
    selectionEdited=Signal()
    def __init__(self,records,parent=None):
        super().__init__(parent);self.records=list(records);self.signature=tuple((r.get('path'),r.get('sha256')) for r in records);self.setWindowTitle('Monthly Median review');self.resize(1000,740);self.setModal(False);self.checks=[];self.preview_buttons=[];self.quality_dialogs=[]
        layout=QVBoxLayout(self);help=QLabel('Preview a Median on the main map to pan/zoom. Return here to choose months; changes apply only with Accept selected Medians.');help.setWordWrap(True);layout.addWidget(help)
        scroll=QScrollArea();scroll.setWidgetResizable(True);body=QWidget();grid=QGridLayout(body);scroll.setWidget(body);layout.addWidget(scroll)
        for index,record in enumerate(records):
            card=QWidget();column=QVBoxLayout(card);check=QCheckBox('Use '+title(record));check.setChecked(record.get('use',True));check.toggled.connect(lambda checked:self.selectionEdited.emit());column.addWidget(check);self.checks.append(check)
            picture=QLabel();picture.setAlignment(Qt.AlignCenter)
            try:
                data=thumbnail(record);image=QImage(data.data,data.shape[1],data.shape[0],data.strides[0],QImage.Format_RGBA8888).copy();picture.setPixmap(QPixmap.fromImage(image))
            except Exception:picture.setText('Thumbnail unavailable; check the saved Median file.')
            column.addWidget(picture);details=QLabel(f"{record.get('source_count','Unknown')} source scenes · {number(record.get('valid_coverage_percent'))}% valid RGB coverage · SCL {'On' if uses_scl(record) else 'Off'}");details.setWordWrap(True);column.addWidget(details)
            preview=QPushButton('Preview on map');preview.setEnabled(Path(record.get('path','')).is_file());preview.clicked.connect(lambda checked=False,r=record:self.preview(r));column.addWidget(preview);self.preview_buttons.append(preview)
            quality=QPushButton('Quality / provenance');quality.clicked.connect(lambda checked=False,r=record:self.quality(r));column.addWidget(quality);grid.addWidget(card,index//2,index%2)
        accept=QPushButton('Accept selected Medians');action_style(accept);accept.clicked.connect(lambda:self.selectionAccepted.emit([c.isChecked() for c in self.checks]));layout.addWidget(accept)
    def preview(self,record):self.hide();self.previewRequested.emit(record)
    def quality(self,record):
        dialog=MedianQualityDialog(record,self);self.quality_dialogs.append(dialog);dialog.show()
