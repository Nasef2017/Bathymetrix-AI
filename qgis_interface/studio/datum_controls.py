"""Explicit source-datum choice;blank is not a scientific default."""
from .qt_compat import Signal
from .compact_controls import ReadableComboBox as QComboBox
class DatumCombo(QComboBox):
    textChanged=Signal(str)
    def __init__(self):
        super().__init__()
        for code,label in [('EGM2008','EGM2008 · geoid heights'),('MSL','MSL · Mean Sea Level'),('LAT','LAT · Lowest Astronomical Tide'),('HAT','HAT · Highest Astronomical Tide'),('MHWS','MHWS · Mean High Water Springs'),('MHWN','MHWN · Mean High Water Neaps'),('MLWN','MLWN · Mean Low Water Neaps'),('MLWS','MLWS · Mean Low Water Springs'),('MLLW','MLLW · Mean Lower Low Water')]:self.addItem(label,code)
        self.setCurrentIndex(-1);self.setPlaceholderText('Choose source vertical datum');self.currentIndexChanged.connect(lambda:self.textChanged.emit(self.text()))
    def text(self):return self.currentData() or ''
    def setText(self,value):self.setCurrentIndex(self.findData(str(value).strip().upper()))
    def clear(self):self.setCurrentIndex(-1)
