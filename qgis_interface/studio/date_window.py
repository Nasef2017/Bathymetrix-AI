"""Two-handle date range; integer Julian days, no data fetching."""
from .qt_compat import Qt,Signal,QPointF,QRectF,QSize
from .qt_compat import QPainter,QColor,QPen
from .qt_compat import QWidget

class DateWindowSlider(QWidget):
    valuesChanged=Signal(int,int)
    def __init__(self,minimum,maximum,lower,upper,parent=None):
        super().__init__(parent)
        self.minimum=int(minimum);self.maximum=max(self.minimum,int(maximum));self.lower=self.minimum;self.upper=self.maximum;self.active=0;self.dragging=False
        self.setMinimumWidth(160);self.setMinimumHeight(34);self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName('Loaded point date filter')
        self.setToolTip('Drag Start and End to filter loaded point dates. Left/Right: one day. Page Up/Down: 30 days. Up/Down: choose handle. Download request dates are separate.')
        self.setValues(lower,upper)
    def sizeHint(self):return QSize(520,34)
    def values(self):return self.lower,self.upper
    def setDomain(self,minimum,maximum):
        self.minimum=int(minimum);self.maximum=max(self.minimum,int(maximum));self.setValues(self.lower,self.upper);self.update()
    def setValues(self,lower,upper):
        low=max(self.minimum,min(self.maximum,int(lower)));high=max(low,min(self.maximum,int(upper)))
        if (low,high)==self.values():return
        self.lower,self.upper=low,high;self.setAccessibleDescription('Start Julian day '+str(low)+', End Julian day '+str(high));self.update();self.valuesChanged.emit(low,high)
    def position(self,value):
        return 14+(self.width()-28)*(value-self.minimum)/max(1,self.maximum-self.minimum)
    def valueAt(self,x):
        fraction=max(0.,min(1.,(x-14)/max(1,self.width()-28)))
        return round(self.minimum+fraction*(self.maximum-self.minimum))
    def moveHandle(self,value):
        if self.active==0:self.setValues(min(value,self.upper),self.upper)
        else:self.setValues(self.lower,max(value,self.lower))
    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.Antialiasing);y=self.height()/2;left=self.position(self.lower);right=self.position(self.upper)
        p.setPen(QPen(QColor('#d5dfeb'),6,Qt.SolidLine,Qt.RoundCap));p.drawLine(QPointF(14,y),QPointF(self.width()-14,y))
        p.setPen(QPen(QColor('#176fc0' if self.isEnabled() else '#a5b3c3'),6,Qt.SolidLine,Qt.RoundCap));p.drawLine(QPointF(left,y),QPointF(right,y))
        for index,x in enumerate((left,right)):
            selected=self.hasFocus() and self.active==index;p.setPen(QPen(QColor('#176fc0' if self.isEnabled() else '#a5b3c3'),2));p.setBrush(QColor('#176fc0' if selected else '#ffffff'));p.drawEllipse(QPointF(x,y),8,8)
            p.setPen(QPen(QColor('#ffffff' if selected else '#176fc0'),1));p.drawLine(QPointF(x-2,y-3),QPointF(x-2,y+3));p.drawLine(QPointF(x+2,y-3),QPointF(x+2,y+3))
    def mousePressEvent(self,event):
        if event.button()!=Qt.LeftButton:return super().mousePressEvent(event)
        x=event.position().x();a,b=self.position(self.lower),self.position(self.upper)
        self.active=(0 if x<a else 1) if a==b else (0 if abs(x-a)<abs(x-b) else 1)
        self.dragging=True;self.setFocus(Qt.MouseFocusReason);center=a if self.active==0 else b;self.drag_offset=x-center if abs(x-center)<=10 else 0;self.drag_origin=x;self.drag_moved=abs(x-center)>10
        if self.drag_moved:self.moveHandle(self.valueAt(x))
        event.accept()
    def mouseMoveEvent(self,event):
        if self.dragging:
            if abs(event.position().x()-self.drag_origin)>=1:self.drag_moved=True;self.moveHandle(self.valueAt(event.position().x()-self.drag_offset))
            event.accept()
        else:super().mouseMoveEvent(event)
    def mouseReleaseEvent(self,event):
        if event.button()==Qt.LeftButton and self.dragging:
            if self.drag_moved:self.moveHandle(self.valueAt(event.position().x()-self.drag_offset))
            self.dragging=False;event.accept()
        else:super().mouseReleaseEvent(event)
    def keyPressEvent(self,event):
        key=event.key()
        if key in (Qt.Key_Up,Qt.Key_Down):self.active=1-self.active;self.update();event.accept();return
        current=self.lower if self.active==0 else self.upper
        if key in (Qt.Key_Left,Qt.Key_Right,Qt.Key_PageUp,Qt.Key_PageDown,Qt.Key_Home,Qt.Key_End):
            value={Qt.Key_Left:current-1,Qt.Key_Right:current+1,Qt.Key_PageUp:current+30,Qt.Key_PageDown:current-30,Qt.Key_Home:self.minimum,Qt.Key_End:self.maximum}[key]
            self.moveHandle(value);event.accept();return
        super().keyPressEvent(event)
    def focusInEvent(self,event):super().focusInEvent(event);self.update()
    def focusOutEvent(self,event):super().focusOutEvent(event);self.update()
