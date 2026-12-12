"""Display-only colorbar with readable numeric endpoints on the bar."""
import math
from .qt_compat import Qt
from .qt_compat import QFrame,QHBoxLayout,QLabel
class LegendBar(QFrame):
    def __init__(self):
        super().__init__();self.setMinimumHeight(30);self.setMaximumHeight(34);self.setLayoutDirection(Qt.LeftToRight)
        layout=QHBoxLayout(self);layout.setContentsMargins(4,3,4,3)
        self.minimum=QLabel();self.maximum=QLabel();layout.addWidget(self.minimum);layout.addStretch();layout.addWidget(self.maximum)
        for label in (self.minimum,self.maximum):label.setStyleSheet('background:rgba(255,255,255,225);color:#17334e;padding:1px 3px;border-radius:2px;font-size:11px');label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    def set_limits(self,minimum=None,maximum=None):
        def number(value):
            try:return f'{float(value):.3f}' if math.isfinite(float(value)) else 'Unknown'
            except (ValueError,TypeError):return 'Unknown'
        self.minimum.setText('Min '+number(minimum));self.maximum.setText('Max '+number(maximum))
        known=minimum is not None or maximum is not None;self.minimum.setVisible(known);self.maximum.setVisible(known)
