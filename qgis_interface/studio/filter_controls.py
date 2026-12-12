"""Readable depth-filter controls and live slope-angle sketch."""
import math
from .qt_compat import Qt,QPointF,QRectF
from .qt_compat import QPainter,QPen,QColor
from .qt_compat import QWidget,QHBoxLayout,QVBoxLayout,QLabel,QDoubleSpinBox,QComboBox
from .ui_localization import InterfaceComboBox as QComboBox
class AngleSketch(QWidget):
    def __init__(self):super().__init__();self.angle=35.;self.setFixedSize(100,58)
    def set_angle(self,value):self.angle=value;self.update()
    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.Antialiasing);origin=QPointF(10,48);r=43
        p.setPen(QPen(QColor('#8795a5'),1));p.drawLine(origin,QPointF(89,48))
        theta=math.radians(self.angle);p.setPen(QPen(QColor('#176fc0'),2));p.drawLine(origin,QPointF(10+r*math.cos(theta),48-r*math.sin(theta)))
        p.setPen(QPen(QColor('#d58b22'),1));p.drawArc(QRectF(-7,31,34,34),0,round(self.angle*16));p.drawText(49,17,f'{self.angle:g}°');p.end()
class FilterControls(QWidget):
    def __init__(self):
        super().__init__();layout=QVBoxLayout(self);layout.setContentsMargins(0,0,0,0)
        column=QHBoxLayout();layout.addLayout(column);column.addWidget(QLabel('Slope limit'))
        self.slope=QDoubleSpinBox();self.slope.setRange(0,90);self.slope.setDecimals(1);self.slope.setValue(35);self.slope.setSuffix('°');column.addWidget(self.slope)
        self.sketch=AngleSketch();column.addWidget(self.sketch);column.addStretch();self.slope.valueChanged.connect(self.sketch.set_angle)
        second=QHBoxLayout();layout.addLayout(second);second.addWidget(QLabel('Spatial median'));self.size=QComboBox()
        for size in (3,5,7):self.size.addItem(f'{size}×{size}',size)
        second.addWidget(self.size);second.addStretch()
    def settings(self):return dict(median_size=self.size.currentData(),slope_limit=self.slope.value())
    def restore(self,settings):
        self.slope.blockSignals(True);self.size.blockSignals(True)
        self.slope.setValue(settings.get('slope_limit',35));self.sketch.set_angle(self.slope.value());index=self.size.findData(settings.get('median_size',3));self.size.setCurrentIndex(max(0,index));self.slope.blockSignals(False);self.size.blockSignals(False)

