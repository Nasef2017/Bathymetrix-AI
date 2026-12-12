"""Explicit channel mapping for single-band or multi-band monthly TIFFs."""
import calendar,datetime
from pathlib import Path
import rasterio
from .qt_compat import Qt
from .qt_compat import QDialog,QVBoxLayout,QHBoxLayout,QLabel,QComboBox,QPushButton,QFileDialog,QTableWidget,QTableWidgetItem,QMessageBox
from .ui_localization import InterfaceComboBox as QComboBox
from ...core.studio_adapters.monthly_import import guess_band
from ...core.studio_adapters.engine import workflow
from ...core.studio_adapters.sensors import sensor_schema
class CompositeDialog(QDialog):
    def __init__(self,year,parent=None):
        super().__init__(parent);self.setWindowTitle('Add monthly composite');self.resize(830,560)
        layout=QVBoxLayout(self);row=QHBoxLayout();layout.addLayout(row)
        self.sensor=QComboBox();self.sensor.addItems(['Sentinel','Landsat']);row.addWidget(QLabel('Sensor'));row.addWidget(self.sensor)
        self.year=QComboBox();self.year.addItems([str(y) for y in range(2018,datetime.date.today().year+1)]);self.year.setCurrentText(str(year));row.addWidget(QLabel('Year'));row.addWidget(self.year)
        self.month=QComboBox()
        for month in range(1,13):self.month.addItem(calendar.month_name[month],month)
        row.addWidget(QLabel('Month'));row.addWidget(self.month)
        self.encoding=QComboBox();self.encoding.addItem('Choose pixel encoding...',None);self.encoding.addItem('Physical Surface Reflectance - already decoded','physical');self.encoding.addItem('Source DN - apply documented scale/offset','source_dn');layout.addWidget(self.encoding)
        help=QLabel('Add separate single-band TIFFs or one multi-band TIFF. Map every channel explicitly; channel order is never assumed. Unused channels may be ignored. Sentinel requires12 SR bands; Landsat8/9 requires7. Optional SCL/QA_PIXEL remains categorical. No composite is recalculated.');help.setWordWrap(True);layout.addWidget(help)
        self.table=QTableWidget(0,3);self.table.setHorizontalHeaderLabels(['Input TIFF','Channel / description','Band identity']);self.table.horizontalHeader().setStretchLastSection(True);layout.addWidget(self.table)
        actions=QHBoxLayout();layout.addLayout(actions);add=QPushButton('Add TIFF file(s)...');add.clicked.connect(self.choose);actions.addWidget(add);actions.addStretch();self.accept_button=QPushButton('Add composite');self.accept_button.clicked.connect(self.validate);actions.addWidget(self.accept_button)
        self.files=[];self.entries=[];self.sensor.currentTextChanged.connect(self.populate)
    def choose(self):
        paths,_=QFileDialog.getOpenFileNames(self,'Monthly composite TIFF file(s)','','GeoTIFF (*.tif *.tiff)')
        self.files=list(dict.fromkeys(self.files+paths))
        try:self.populate()
        except (OSError,ValueError) as error:QMessageBox.information(self,'Cannot read TIFF',str(error))
    def populate(self,*args):
        previous={(path,index):self.table.cellWidget(row,2).currentText() for row,(path,index,_) in enumerate(self.entries) if self.table.cellWidget(row,2)}
        entries=[]
        for path in self.files:
            with rasterio.open(path) as src:
                if not src.crs:raise ValueError('TIFF has no declared CRS: '+Path(path).name)
                for index in src.indexes:entries.append((path,index,src.descriptions[index-1] or ''))
        self.entries=entries;self.table.setRowCount(len(entries));schema=sensor_schema(self.sensor.currentText())
        for row,(path,index,description) in enumerate(entries):
            for col,text in enumerate((Path(path).name,str(index)+(' - '+description if description else ''))):
                item=QTableWidgetItem(text);item.setToolTip(path);item.setFlags(item.flags()&~Qt.ItemIsEditable);self.table.setItem(row,col,item)
            combo=QComboBox();combo.addItem('Choose band...');combo.addItems(schema.bands);combo.addItem('SCL' if schema.name=='Sentinel-2' else 'QA_PIXEL');combo.addItem('Ignore channel')
            guess=previous.get((path,index)) or guess_band(description,self.sensor.currentText())
            if not guess and len([v for v in entries if v[0]==path])==1:guess=guess_band(path,self.sensor.currentText())
            if combo.findText(guess)>=0:combo.setCurrentText(guess)
            self.table.setCellWidget(row,2,combo)
        self.table.resizeColumnToContents(0);self.table.resizeColumnToContents(1)
    def specification(self):
        mapping={};channels=set()
        for row,(path,index,_) in enumerate(self.entries):
            band=self.table.cellWidget(row,2).currentText()
            if band=='Ignore channel':continue
            if band=='Choose band...':raise ValueError('Assign or explicitly ignore every channel')
            if band in mapping:raise ValueError('Duplicate band: '+band)
            if (path,index) in channels:raise ValueError('A source channel cannot represent multiple bands')
            channels.add((path,index));mapping[band]=dict(path=path,index=index)
        schema=sensor_schema(self.sensor.currentText());missing=set(schema.bands)-set(mapping)
        if missing:raise ValueError('Missing bands: '+','.join(sorted(missing)))
        if not self.encoding.currentData():raise ValueError('Choose physical SR or source DN encoding')
        return dict(paths=mapping,sensor=self.sensor.currentText(),year=int(self.year.currentText()),month=self.month.currentData(),encoding=self.encoding.currentData())
    def validate(self):
        try:self.specification()
        except ValueError as error:QMessageBox.information(self,'Check composite',str(error));return
        self.accept()
