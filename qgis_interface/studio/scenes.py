"""Monthly review state and Excel-like month sheets."""
import calendar
import json
import math
import re
import datetime
from .qt_compat import Qt,Signal
from .qt_compat import (QWidget,QVBoxLayout,QHBoxLayout,QTabWidget,QTableWidget,QTableWidgetItem,
    QPushButton,QLabel,QSlider,QAbstractItemView,QFrame,QSizePolicy,QMenu,QInputDialog)
from .ui_localization import InterfaceTabWidget as QTabWidget
from ...core.studio_adapters.providers import public_href
from ...core.studio_adapters.coverage import eligible
from ...core.studio_adapters.products import product_label

def scene_key(item):
    return "::".join(str(item.get(k,"")) for k in ("_provider","collection","id"))

def cloud_percent(item):
    value=item.get("properties",{}).get("eo:cloud_cover")
    if isinstance(value,bool):return None
    try:value=float(value)
    except (TypeError,ValueError):return None
    return value if math.isfinite(value) and 0<=value<=100 else None

def column_value(item,col):
    props=item.get('properties',{})
    return {2:props.get('datetime',props.get('start_datetime','Unknown')),3:cloud_percent(item),4:item.get('_roi_coverage_percent'),5:item.get('_provider','Unknown')+' / '+props.get('platform','Unknown'),6:item.get('id','')}[col]
def scalar(value,col):
    if col in (3,4):return float(value)
    if col==2:
        date=datetime.datetime.fromisoformat(str(value).replace('Z','+00:00'))
        return (date if date.tzinfo else date.replace(tzinfo=datetime.timezone.utc)).timestamp()
    return str(value).casefold()
def matches(value,query,col):
    query=query.strip()
    if not query:return True
    match=re.match(r'^(<=|>=|!=|=|<|>)\s*(.+)$',query)
    try:
        if match:
            a,b=scalar(value,col),scalar(match[2],col);op=match[1]
            if col==2 and re.fullmatch(r'\d{4}-\d{2}-\d{2}',match[2]):
                if op=='=':return b<=a<b+86400
                if op=='!=':return not b<=a<b+86400
                if op=='<=':return a<b+86400
                if op=='>':return a>=b+86400
            return {'<':lambda:a<b,'>':lambda:a>b,'<=':lambda:a<=b,'>=':lambda:a>=b,'=':lambda:a==b,'!=':lambda:a!=b}[op]()
        if '..' in query and col in (2,3,4):
            low,high=query.split('..',1)
            if col==2 and re.fullmatch(r'\d{4}-\d{2}-\d{2}',high.strip()):return scalar(low,col)<=scalar(value,col)<scalar(high,col)+86400
            return scalar(low,col)<=scalar(value,col)<=scalar(high,col)
        return query.casefold() in str(value).casefold()
    except (ValueError,TypeError):return False
class SortItem(QTableWidgetItem):
    def __lt__(self,other):
        left=self.data(Qt.UserRole+1);right=other.data(Qt.UserRole+1)
        if left is None or right is None:return super().__lt__(other)
        return left<right

class SceneSelection:
    def __init__(self):
        self.items=[];self.selected=set();self.cloud_max=10;self.months=[];self.filters={}
    def set_items(self,items,months):
        self.items=items;self.months=sorted(set(months))
        self.selected.intersection_update({scene_key(i) for i in items})
    def visible(self,month):
        return [i for i in self.items if i.get("_month")==month and eligible(i) and cloud_percent(i) is not None and cloud_percent(i)<=self.cloud_max and all(matches(column_value(i,int(col)),q,int(col)) for col,q in self.filters.get(str(month),{}).items())]
    def diagnostics(self,month=None):
        pool=[i for i in self.items if month is None or i.get("_month")==month]
        ineligible=sum(not eligible(i) for i in pool)
        elig=[i for i in pool if eligible(i)]
        unknown_cloud=sum(cloud_percent(i) is None for i in elig)
        cloud_ok=[i for i in elig if cloud_percent(i) is not None and cloud_percent(i)<=self.cloud_max]
        cloud_hidden=len(elig)-unknown_cloud-len(cloud_ok)
        filters=self.filters.get(str(month),{}) if month is not None else {}
        if month is not None:
            shown=sum(all(matches(column_value(i,int(col)),q,int(col)) for col,q in filters.items()) for i in cloud_ok)
        else:
            shown=sum(len(self.visible(m)) for m in self.months)
        return {"total":len(pool),"ineligible":ineligible,"unknown_cloud":unknown_cloud,"cloud_hidden":cloud_hidden,"filter_hidden":max(0,len(cloud_ok)-shown),"visible":shown}
    def active_selected(self):
        visible={scene_key(i) for month in self.months for i in self.visible(month)}
        return [i for i in self.items if scene_key(i) in self.selected and scene_key(i) in visible]
    def toggle_all(self,month):
        keys={scene_key(i) for i in self.visible(month)}
        if keys and keys<=self.selected:self.selected.difference_update(keys)
        else:self.selected.update(keys)
    def state(self):
        return {"selected":sorted(self.selected),"cloud_max":self.cloud_max,"column_filters":self.filters}
    def restore(self,state):
        self.filters=state.get("column_filters",{})
        self.cloud_max=max(0,min(100,int(state.get("cloud_max",10))))
        self.selected=set(state.get("selected",[])) & {scene_key(i) for i in self.items}

class SceneBrowser(QFrame):
    previewRequested=Signal(dict)
    selectionChanged=Signal()
    cloudChanged=Signal(int)
    def __init__(self):
        super().__init__();self.model=SceneSelection();self.sheets={};self.active_preview_key=None;self.sorts={}
        self.setFrameShape(QFrame.StyledPanel);self.setStyleSheet("SceneBrowser {background:white;border:1px solid #ccd8e6;}");self.setAutoFillBackground(True)
        layout=QVBoxLayout(self);layout.setContentsMargins(8,8,8,8);layout.setSpacing(7)
        self.cloud_toolbar=QFrame();self.cloud_toolbar.setFixedHeight(38);bar=QHBoxLayout(self.cloud_toolbar);bar.setContentsMargins(0,0,0,0);self.cloud_label=QLabel("Maximum scene cloud: 10%")
        bar.addWidget(self.cloud_label);self.cloud=QSlider(Qt.Horizontal);self.cloud.setRange(0,100);self.cloud.setValue(10);self.cloud.setTracking(False)
        bar.addWidget(self.cloud,1);layout.addWidget(self.cloud_toolbar)
        self.cloud.sliderMoved.connect(lambda v:self.cloud_label.setText(f"Maximum scene cloud: {v}%"))
        self.cloud.valueChanged.connect(self.filter_cloud)
        self.summary=QLabel("No source scenes loaded.");self.summary.setWordWrap(True);layout.addWidget(self.summary)
        self.tabs=QTabWidget();self.tabs.setMinimumWidth(0);self.tabs.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Expanding);self.tabs.setTabPosition(QTabWidget.South);layout.addWidget(self.tabs)
        self.setMinimumHeight(230);self.setMinimumWidth(0);self.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Expanding)
    def set_items(self,items,months,state=None):
        current=self.tabs.currentIndex();self.model.set_items(items,months)
        if state:self.model.restore(state);self.sorts=state.get("column_sorts",{})
        self.cloud.blockSignals(True);self.cloud.setValue(self.model.cloud_max);self.cloud.blockSignals(False)
        self.cloud_label.setText(f"Maximum scene cloud: {self.model.cloud_max}%")
        self.tabs.clear();self.sheets={}
        for month in self.model.months:
            page=QWidget();column=QVBoxLayout(page);column.setContentsMargins(3,3,3,3)
            header=QHBoxLayout();button=QPushButton("Select All");button.clicked.connect(lambda checked=False,m=month:self.select_all(m))
            header.addWidget(button);counter=QLabel();counter.setWordWrap(True);counter.setMinimumWidth(0);header.addWidget(counter,1);header.addStretch();hint=QLabel('Sort: click · Filter: right-click');hint.setWordWrap(True);hint.setMinimumWidth(0);header.addWidget(hint,1);column.addLayout(header)
            table=QTableWidget(0,7);table.setMinimumHeight(100);table.setMinimumWidth(0);table.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Expanding);table.setHorizontalHeaderLabels(["Use","RGB","Acquired (UTC)","Cloud %*","ROI footprint %","Source / sensor","Scene ID"])
            table.setSelectionBehavior(QAbstractItemView.SelectRows);table.setEditTriggers(QAbstractItemView.NoEditTriggers)
            table.itemChanged.connect(lambda cell,m=month:self.changed(m,cell))
            table.cellClicked.connect(lambda row,col,m=month:self.row_clicked(m,row,col))
            table.horizontalHeader().setToolTip('Click a column to sort; right-click a data column to filter. Numeric filters: <=10 or 2..10; text: contains; dates: ISO UTC.')
            table.horizontalHeader().setContextMenuPolicy(Qt.CustomContextMenu);table.horizontalHeader().customContextMenuRequested.connect(lambda pos,m=month:self.column_menu(m,pos))
            table.horizontalHeader().sortIndicatorChanged.connect(lambda col,order,m=month:self.remember_sort(m,col,order))
            column.addWidget(table);self.tabs.addTab(page,calendar.month_abbr[month]);self.sheets[month]=(button,counter,table)
        if state and state.get("active_month") in self.sheets:self.tabs.setCurrentIndex(self.model.months.index(state["active_month"]))
        elif current>=0:self.tabs.setCurrentIndex(min(current,max(0,len(self.sheets)-1)))
        self.render()
    def remember_sort(self,month,col,order):self.sorts[str(month)]=[col,0 if order==Qt.AscendingOrder else 1]
    def set_column_filter(self,month,col,query):
        self.model.filters.setdefault(str(month),{})[str(col)]=query;self.render();self.selectionChanged.emit()
    def column_menu(self,month,pos):
        table=self.sheets[month][2];header=table.horizontalHeader();col=header.logicalIndexAt(pos)
        if col<0:return
        menu=QMenu(table);ascending=menu.addAction('Sort ascending');descending=menu.addAction('Sort descending')
        filtered=menu.addAction('Filter column...') if col>=2 else None;clear=menu.addAction('Clear column filter') if col>=2 else None
        action=menu.exec(header.mapToGlobal(pos))
        if action==ascending:table.sortItems(col,Qt.AscendingOrder)
        elif action==descending:table.sortItems(col,Qt.DescendingOrder)
        elif action==filtered and filtered is not None:
            query,ok=QInputDialog.getText(self,'Column filter','Contains text, =value, <=value, >=value or lower..upper. Dates: YYYY-MM-DD (UTC).',text=self.model.filters.get(str(month),{}).get(str(col),''))
            if ok:self.set_column_filter(month,col,query)
        elif action==clear and clear is not None:self.set_column_filter(month,col,'')
    def set_preview(self,item):
        self.active_preview_key=scene_key(item) if item else None
        for _,_,table in self.sheets.values():
            for row in range(table.rowCount()):
                button=table.cellWidget(row,1)
                if button:button.setChecked(table.item(row,0).data(Qt.UserRole)==self.active_preview_key)
    def filter_cloud(self,value):
        self.model.cloud_max=value;self.cloud_label.setText(f"Maximum scene cloud: {value}%");self.render();self.cloudChanged.emit(value);self.selectionChanged.emit()
    def _update_summary(self):
        active=len(self.model.active_selected());stored=len(self.model.selected)
        stats=self.model.diagnostics()
        parts=[f"ROI footprint >95%",f"Loaded: {stats['total']}",f"Shown (cloud <= {self.model.cloud_max}%): {stats['visible']}",f"Selected: {active}"]
        if stored-active:parts.append(f"Hidden selections: {stored-active} (not downloaded)")
        if stats['cloud_hidden']:parts.append(f"Hidden by cloud: {stats['cloud_hidden']}")
        if stats['unknown_cloud']:parts.append(f"Unknown cloud: {stats['unknown_cloud']} (not eligible)")
        if stats['filter_hidden']:parts.append(f"Hidden by column filters: {stats['filter_hidden']}")
        text=" · ".join(parts)
        if stats['total'] and stats['visible']==0 and stats['cloud_hidden']:
            text+=f" — Raise the Maximum scene cloud slider above {self.model.cloud_max}% to view scenes."
        elif stats['total'] and stats['visible']==0 and stats['filter_hidden']:
            text+=" — Clear column filters to view scenes."
        self.summary.setText(text)
    def render(self):
        for month,(button,counter,table) in self.sheets.items():
            for col in range(2,7):
                header=table.horizontalHeaderItem(col);base=header.text().removeprefix('▾ ');query=self.model.filters.get(str(month),{}).get(str(col),'');header.setText(('▾ ' if query else '')+base);header.setToolTip('Filter: '+query if query else 'No column filter. Right-click to filter.')
            items=self.model.visible(month);table.blockSignals(True);table.setSortingEnabled(False);table.setRowCount(len(items))
            for row,item in enumerate(items):
                check=QTableWidgetItem();check.setFlags(Qt.ItemIsEnabled|Qt.ItemIsUserCheckable)
                check.setData(Qt.UserRole,scene_key(item));check.setCheckState(Qt.Checked if scene_key(item) in self.model.selected else Qt.Unchecked);table.setItem(row,0,check)
                preview=QPushButton("Preview");preview.setCheckable(True);preview.setChecked(scene_key(item)==self.active_preview_key);preview.setToolTip("Toggle cached Scene RGB on/off");preview.clicked.connect(lambda checked=False,i=item:self.previewRequested.emit(i));table.setCellWidget(row,1,preview)
                props=item.get("properties",{})
                values=[props.get("datetime",props.get("start_datetime","Unknown")),f"{cloud_percent(item):.2f}",f'{item["_roi_coverage_percent"]:.2f}',item.get("_provider","Unknown")+" / "+props.get("platform","Unknown"),item["id"]]
                tooltip=json.dumps({"scene":item["id"],"product":product_label(item),"acquired":values[0],"scene_cloud_percent":cloud_percent(item),"roi_cloud_percent":"Not measured","roi_footprint_percent":item.get("_roi_coverage_percent"),"preview_valid_percent":item.get("_preview_valid_percent"),
                    "source":item.get("_provider"),"assets":{k:public_href(a["href"]) for k,a in item.get("assets",{}).items()}},indent=2)
                for col,value in enumerate(values,2):
                    cell=SortItem(str(value));cell.setData(Qt.UserRole,scene_key(item));
                    try:cell.setData(Qt.UserRole+1,scalar(column_value(item,col),col))
                    except (TypeError,ValueError):pass
                    cell.setToolTip(tooltip);table.setItem(row,col,cell)
            table.setColumnWidth(0,42);table.setColumnWidth(1,76);table.setColumnWidth(2,194);table.setColumnWidth(3,83);table.setColumnWidth(4,125);table.setColumnWidth(5,250);table.setColumnWidth(6,550)
            sort=self.sorts.get(str(month),[2,0]);table.setSortingEnabled(True);table.sortItems(sort[0],Qt.AscendingOrder if sort[1]==0 else Qt.DescendingOrder);table.blockSignals(False);self.update_counter(month)
        self._update_summary()
    def update_counter(self,month):
        button,counter,_=self.sheets[month];items=self.model.visible(month);n=sum(scene_key(i) in self.model.selected for i in items)
        stats=self.model.diagnostics(month)
        text=f"Selected: {n} / {len(items)}"
        if stats['cloud_hidden']:text+=f" ({stats['cloud_hidden']} hidden by cloud > {self.model.cloud_max}%)"
        if stats['unknown_cloud']:text+=f" ({stats['unknown_cloud']} unknown cloud)"
        if stats['filter_hidden']:text+=f" ({stats['filter_hidden']} filtered)"
        counter.setText(text);button.setText("Deselect All" if items and n==len(items) else "Select All");button.setEnabled(bool(items))
        index=self.model.months.index(month);self.tabs.setTabText(index,f"{calendar.month_abbr[month]} ({len(items)})")
    def changed(self,month,cell):
        if cell.column()!=0:return
        key=cell.data(Qt.UserRole)
        if cell.checkState()==Qt.Checked:self.model.selected.add(key)
        else:self.model.selected.discard(key)
        self.update_counter(month)
        self._update_summary()
        self.selectionChanged.emit()
    def row_clicked(self,month,row,col):
        if col not in (0,1):
            key=self.sheets[month][2].item(row,0).data(Qt.UserRole)
            item=next((i for i in self.model.items if scene_key(i)==key),None)
            if item:self.previewRequested.emit(item)
    def select_all(self,month):
        self.model.toggle_all(month);self.render();self.selectionChanged.emit()
    def state(self):
        state=self.model.state();state["column_sorts"]=self.sorts;index=self.tabs.currentIndex()
        state["active_month"]=self.model.months[index] if index>=0 and self.model.months else None
        return state
