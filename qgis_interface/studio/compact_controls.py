"""Readable dropdowns without widening the persistent workflow column."""
from .qt_compat import Qt
from .qt_compat import QComboBox
from .ui_localization import InterfaceComboBox as QComboBox
class ReadableComboBox(QComboBox):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs);self.setMinimumWidth(0);self.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon);self.setMinimumContentsLength(10);self.currentTextChanged.connect(self.setToolTip)
        self.view().setTextElideMode(Qt.ElideNone);self.setMaxVisibleItems(12)
    def showPopup(self):
        screen=self.screen();available=screen.availableGeometry().width()-32 if screen else 900
        from .qt_compat import QtWidgets
        wanted=max([self.width()]+[self.fontMetrics().horizontalAdvance(QtWidgets.QComboBox.itemText(self,i))+56 for i in range(self.count())])
        self.view().setMinimumWidth(min(wanted,available));super().showPopup()
