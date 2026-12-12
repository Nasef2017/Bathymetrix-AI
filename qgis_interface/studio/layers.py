"""Layers sidebar:visibility is display-only,independent of scientific approvals."""
from .qt_compat import Qt,Signal,QTimer,QSignalBlocker
from .qt_compat import QWidget,QVBoxLayout,QTreeWidget,QTreeWidgetItem,QLabel,QAbstractItemView,QPlainTextEdit,QSizePolicy
from .qt_compat import QTextOption
from .legend_bar import LegendBar

class LegendText(QPlainTextEdit):
    def setText(self,text):self.setPlainText(text)
    def text(self):return self.toPlainText()

class LayerTree(QTreeWidget):
    reordered=Signal()
    def __init__(self):
        super().__init__();self.setDragDropMode(QAbstractItemView.InternalMove);self.setDefaultDropAction(Qt.MoveAction);self.setDragEnabled(True);self.setAcceptDrops(True);self.setDropIndicatorShown(True)
    def dropEvent(self,event):
        super().dropEvent(event);self.reordered.emit()
class LayersPanel(QWidget):
    visibilityRequested=Signal(str,bool)
    def __init__(self,map_widget):
        super().__init__();self.map=map_widget;self.updating=False;self.pending_refresh=False
        layout=QVBoxLayout(self);self.tree=LayerTree();self.tree.reordered.connect(self.reordered);self.tree.setHeaderHidden(True);layout.addWidget(self.tree)
        self.legend=LegendText();self.legend.setText('Select a layer to view its legend.');self.legend.setReadOnly(True);self.legend.setWordWrapMode(QTextOption.WrapAnywhere);self.legend.setMinimumWidth(0);self.legend.setMaximumHeight(125);self.legend.setMinimumHeight(72);layout.addWidget(self.legend)
        self.swatch=LegendBar();layout.addWidget(self.swatch);self.swatch.hide()
        self.tree.itemChanged.connect(self.changed);self.tree.currentItemChanged.connect(self.selected)
        self.map.layersChanged.connect(self.schedule_refresh);self.refresh()
    def schedule_refresh(self):
        if not self.pending_refresh:self.pending_refresh=True;QTimer.singleShot(0,self.refresh)
    def refresh(self):
        self.pending_refresh=False
        blocker=QSignalBlocker(self.tree)
        selected=self.tree.currentItem().data(0,Qt.UserRole) if self.tree.currentItem() else None
        self.updating=True;self.tree.clear()
        for key in reversed(self.map.layer_order):
            if key not in self.map.layers:continue
            row=self.map.layers[key]
            if key=='domain' or row.get('internal'):continue
            item=QTreeWidgetItem([row['label']+(' · Needs review' if row.get('stale_after_reset') else '')]);item.setData(0,Qt.UserRole,key);item.setFlags((item.flags()|Qt.ItemIsUserCheckable|Qt.ItemIsDragEnabled)&~Qt.ItemIsDropEnabled);item.setCheckState(0,Qt.Checked if row['visible'] else Qt.Unchecked);item.setToolTip(0,row['label']+('\n'+row['source_path'] if row.get('source_path') else ''));self.tree.addTopLevelItem(item)
            if row.get('stale_after_reset'):item.setFlags(item.flags()&~Qt.ItemIsUserCheckable)
            if key==selected:self.tree.setCurrentItem(item)
        self.updating=False;self.selected(self.tree.currentItem(),None)
    def reordered(self):
        self.map.reorder_layers([self.tree.topLevelItem(i).data(0,Qt.UserRole) for i in range(self.tree.topLevelItemCount())])
    def changed(self,item,column):
        if not self.updating:
            key=item.data(0,Qt.UserRole);visible=item.checkState(0)==Qt.Checked
            self.map.set_layer_visibility(key,visible);self.visibilityRequested.emit(key,visible)
    def selected(self,item,previous):
        if item is None:self.legend.setText('Select a layer to view its legend.');self.swatch.hide();return
        row=self.map.layers.get(item.data(0,Qt.UserRole))
        if not row:return
        meta=row.get('legend',{})
        text=row['label']+chr(10)+str(meta.get('description',row.get('kind','')))
        self.swatch.set_limits(meta.get('minimum'),meta.get('maximum'))
        if row.get('source_path'):text+=chr(10)+row['source_path']
        self.legend.setText(text);self.legend.setToolTip(text)
        self.swatch.setStyleSheet('background:'+meta.get('color','#1375be'));self.swatch.setVisible(bool(meta.get('color')))
