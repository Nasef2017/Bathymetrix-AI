"""Median-style OSW cards; one exclusive polygon selection, no numeric parameters."""
from pathlib import Path
import rasterio
from shapely.geometry import shape
from .qt_compat import Qt,Signal,QPointF
from .qt_compat import QImage,QPixmap,QPainter,QPainterPath,QPen,QColor
from .qt_compat import QDialog,QVBoxLayout,QGridLayout,QWidget,QScrollArea,QLabel,QPushButton,QRadioButton,QButtonGroup
from .median_display import title,thumbnail
from .osw_bridge import polygon
from .display_style import FILL_OPACITY,WATER_COLOR,OSW_COLOR,action_style


def picture(record,polygon_path,kind="osw"):
    data=thumbnail(record);image=QImage(data.data,data.shape[1],data.shape[0],data.strides[0],QImage.Format_RGBA8888).copy()
    if image.width()<300:image=image.scaled(420,280,Qt.KeepAspectRatio,Qt.FastTransformation)
    with rasterio.open(record['path']) as src:
        geometry=shape(polygon(polygon_path,src.crs));inverse=~src.transform;sx=image.width()/src.width;sy=image.height()/src.height
    painter=QPainter(image);painter.setRenderHint(QPainter.Antialiasing);outline=QColor(WATER_COLOR if kind=="water" else "#d7b54d");outline.setAlpha(166);fill=QColor(WATER_COLOR if kind=="water" else OSW_COLOR);fill.setAlphaF(FILL_OPACITY);painter.setPen(QPen(outline,0.65));painter.setBrush(fill)
    for part in ([geometry] if geometry.geom_type=='Polygon' else geometry.geoms):
        path=QPainterPath();path.setFillRule(Qt.OddEvenFill)
        for ring in [part.exterior,*part.interiors]:
            for index,(x,y,*_) in enumerate(ring.coords):
                col,row=inverse*(x,y);point=QPointF(col*sx,row*sy)
                if index==0:path.moveTo(point)
                else:path.lineTo(point)
            path.closeSubpath()
        painter.drawPath(path)
    painter.end();return image


class OswReviewDialog(QDialog):
    previewRequested=Signal(object)
    candidateAccepted=Signal(str)
    def __init__(self,rows,accepted=False,parent=None,kind="osw"):
        super().__init__(parent);self.setWindowTitle('OSW polygon review');self.resize(1000,740);self.setModal(False);self.rows=rows;self.kind=kind;self.group=QButtonGroup(self);self.radios=[]
        layout=QVBoxLayout(self);help=QLabel('Inspect each polygon over its monthly Median. Choose one polygon to use across all selected images. Generated candidate files are removed after acceptance; source imagery and imported files are preserved.');help.setWordWrap(True);layout.addWidget(help)
        scroll=QScrollArea();scroll.setWidgetResizable(True);body=QWidget();grid=QGridLayout(body);scroll.setWidget(body);layout.addWidget(scroll)
        for index,row in enumerate(rows):
            card=QWidget();column=QVBoxLayout(card);radio=QRadioButton(('Shared polygon · ' if accepted else 'Use polygon from ')+title(row['record']));radio.setEnabled(not accepted);self.group.addButton(radio,index);self.radios.append(radio);column.addWidget(radio)
            label=QLabel();label.setAlignment(Qt.AlignCenter)
            try:label.setPixmap(QPixmap.fromImage(picture(row['record'],row['polygon_path'],kind)))
            except Exception:label.setText('Preview unavailable. Check the local Median and polygon files.')
            column.addWidget(label);button=QPushButton('Preview on map');button.clicked.connect(lambda checked=False,r=row:self.preview(r));column.addWidget(button);grid.addWidget(card,index//2,index%2)
        self.accept_button=QPushButton('Accepted · shared polygon' if accepted else 'Accept one polygon for all images');self.accept_button.setEnabled(False);layout.addWidget(self.accept_button)
        if not accepted:action_style(self.accept_button)
        self.group.idToggled.connect(lambda i,checked:self.accept_button.setEnabled(checked and not accepted))
        self.accept_button.clicked.connect(self.accept_choice)
        if not accepted and self.radios and len({r.get('id') for r in rows})==1:
            self.radios[0].setChecked(True)
    def accept_choice(self):
        index=self.group.checkedId()
        if index>=0:self.candidateAccepted.emit(self.rows[index]['id'])
    def preview(self,row):self.hide();self.previewRequested.emit(row)
