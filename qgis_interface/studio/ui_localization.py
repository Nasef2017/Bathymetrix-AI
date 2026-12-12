"""Display-only localization; canonical semantic values and outputs stay English."""
import json,re
from pathlib import Path
from .qt_compat import QObject,QEvent,QTimer,Qt,QSize,QRect,QPoint,QTranslator,QLibraryInfo,QLocale
from .qt_compat import QAction
from .qt_compat import QApplication,QLabel,QAbstractButton,QLineEdit,QComboBox,QTabWidget,QTableWidget,QTableView,QTreeWidget,QDateEdit,QLayout,QLayoutItem,QWidget
CATALOG=json.loads(Path(__file__).with_name('ui_catalog.json').read_text(encoding='utf-8'))
LANGUAGE='en';ROLE=int(Qt.UserRole)+743

def clean(value):
    value=str(value)
    if re.match(r'^[A-Za-z]:[\\/]|https?://',value):return value
    repairs={'\u0622\u00b7':'\u00b7','\u00e2\u20ac\u00a6':'\u2026','\u00e2\u2030\u00a5':'\u2265','\u00e2\u02c6\u2019':'\u2212','\u00c3\u2014':'\u00d7','\u0623\u2014':'\u00d7','\u00c2\u00b1':'\u00b1','\u0622\u00b1':'\u00b1','\u00c2\u00b2':'\u00b2','\u00ce\u00a3':'\u03a3','\u062e\u00a3':'\u03a3'}
    for old,new in repairs.items():value=value.replace(old,new)
    for _ in range(4):
        for encoding in ('cp1256','cp1252'):
            try:fixed=value.encode(encoding).decode('utf-8')
            except UnicodeError:continue
            if fixed!=value:value=fixed;break
        else:break
    return value

REVERSE={}
for source,translations in CATALOG.items():
    for value in translations.values():REVERSE.setdefault(clean(value),source)

TEMPLATES=[]
for _key in CATALOG:
    if '{' not in _key:continue
    _parts=re.split(r'(\{\w+(?::[^{}]*)?\})',_key);_pattern=''.join('(?P<'+p[1:-1].split(':',1)[0]+'>.+?)' if p.startswith('{') else re.escape(p) for p in _parts)
    try:TEMPLATES.append((re.compile('^'+_pattern+'$'),_key))
    except re.error:pass

def canonical(value):
    value=clean(value)
    return value if value in CATALOG else REVERSE.get(value,value)

def text(value,code=None):
    code=code or LANGUAGE;source=canonical(value)
    if source in CATALOG:return CATALOG[source].get(code,source)
    for pattern,key in TEMPLATES:
        match=pattern.match(source)
        if match:
            values=match.groupdict()
            for name,spec in re.findall(r'\{(\w+):([^{}]+)\}',key):
                if name in values:
                    try:values[name]=int(values[name]) if spec.endswith('d') else float(values[name])
                    except ValueError:pass
            for name in ('month',):
                if name in values:values[name]=text(values[name],code)
            return CATALOG[key].get(code,key).format(**values)
    timestamp=re.match(r'^(\d{4}-\d\d-\d\dT[^ ]+  )(.*)$',source)
    if timestamp:return timestamp[1]+text(timestamp[2],code)
    if ' \u00b7 ' in source:return ' \u00b7 '.join(text(part,code) for part in source.split(' \u00b7 '))
    parts=source.split(' ',1)
    if parts[0] in {'Training','Tuning','Matching','Preparing','Loading','Downloading','Scoring','Month'} and len(parts)>1:return text(parts[0],code)+' '+text(parts[1],code)
    months={'January':'Jan','February':'Feb','March':'Mar','April':'Apr','June':'Jun','July':'Jul','August':'Aug','September':'Sep','October':'Oct','November':'Nov','December':'Dec'}
    match=re.match(r'^(January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Oct|Nov|Dec)([ \(#].*|$)',source)
    if match:
        month=months.get(match[1],match[1]);return CATALOG.get(month,{}).get(code,match[1])+match[2]
    # Reuse exact translated prefixes in dynamic status/quality captions.
    for key in sorted(CATALOG,key=len,reverse=True):
        if len(key)<4:continue
        if source.startswith(key+': ') or source.startswith(key+' / ') or source.startswith(key+' \u00b7 '):return CATALOG[key].get(code,key)+source[len(key):]
    return source

class InterfaceComboBox(QComboBox):
    def addItem(self,*args):
        super().addItem(*args);position=0 if isinstance(args[0],str) else 1
        QComboBox.setItemData(self,self.count()-1,args[position],ROLE)
    def addItems(self,values):
        for value in values:self.addItem(value)
    def insertItem(self,index,*args):
        super().insertItem(index,*args);position=0 if isinstance(args[0],str) else 1;QComboBox.setItemData(self,index,args[position],ROLE)
    def setItemText(self,index,value):
        QComboBox.setItemData(self,index,value,ROLE);QComboBox.setItemText(self,index,value)
    def itemText(self,index):
        value=QComboBox.itemData(self,index,ROLE)
        return str(value) if value is not None else QComboBox.itemText(self,index)
    def currentText(self):return self.itemText(self.currentIndex()) if self.currentIndex()>=0 else QComboBox.currentText(self)
    def findText(self,value,*args):
        for i in range(self.count()):
            if self.itemText(i)==value:return i
        return QComboBox.findText(self,value,*args)
    def setCurrentText(self,value):
        index=self.findText(value)
        if index>=0:self.setCurrentIndex(index)
        else:QComboBox.setCurrentText(self,value)

class InterfaceTabWidget(QTabWidget):
    def addTab(self,widget,*args):
        widget.setProperty('_ui_tab_source',str(args[-1]));return QTabWidget.addTab(self,widget,*args)
    def insertTab(self,index,widget,*args):
        widget.setProperty('_ui_tab_source',str(args[-1]));return QTabWidget.insertTab(self,index,widget,*args)
    def setTabText(self,index,value):
        widget=self.widget(index)
        if widget:widget.setProperty('_ui_tab_source',value)
        QTabWidget.setTabText(self,index,value)
    def tabText(self,index):
        widget=self.widget(index);value=widget.property('_ui_tab_source') if widget else None
        return str(value) if value is not None else QTabWidget.tabText(self,index)

class Localizer(QObject):
    def __init__(self,root,extra_roots=()):
        super().__init__(root);self.root=root;self.roots=[root]+[r for r in extra_roots if r is not None and r is not root];self.code='en';self.busy=False;self.timer=QTimer(self);self.timer.setSingleShot(True);self.timer.timeout.connect(self.refresh);QApplication.instance().installEventFilter(self)
    def add_root(self,widget):
        if widget is not None and widget not in self.roots:self.roots.append(widget)
    def close(self):
        self.timer.stop();QApplication.instance().removeEventFilter(self)
        translator=getattr(self,'qt_translator',None)
        if translator:QApplication.instance().removeTranslator(translator)
    def eventFilter(self,obj,event):
        if not self.busy and event.type() in (QEvent.Show,QEvent.Polish,QEvent.ChildAdded,QEvent.LayoutRequest):
            if isinstance(obj,QWidget) and obj.objectName() not in ('qt_scrollarea_viewport',) and obj.__class__.__name__ not in ('QTextEdit','QProgressBar','QScrollBar'):
                if self.code=='en' and event.type()==QEvent.LayoutRequest:
                    pages=getattr(self.root,'pages',None)
                    if not (pages and (obj is pages or pages.isAncestorOf(obj) and isinstance(obj,QAbstractButton))):
                        return False
                if any(obj is r or r.isAncestorOf(obj) for r in self.roots):self.timer.start(60)
        return False
    def set_code(self,code):
        global LANGUAGE
        LANGUAGE=code;self.code=code
        direction=Qt.RightToLeft if code=='ar' else Qt.LeftToRight
        for r in list(self.roots):
            try:r.setLayoutDirection(direction)
            except RuntimeError:pass
        self.refresh()
    def field(self,obj,key,getter,setter):
        current=str(getter() or '');previous=obj.property('_ui_display_'+key);source=obj.property('_ui_source_'+key)
        if source is None or current!=previous:source=canonical(current);obj.setProperty('_ui_source_'+key,source)
        desired=text(source,self.code)
        pages=getattr(self.root,'pages',None)
        if (key=='text' and isinstance(obj,QAbstractButton) and self.root.isVisible()
                and obj.minimumWidth()!=obj.maximumWidth() and pages and pages.isAncestorOf(obj)):
            # Allocated button width depends on its text. Using it here made a
            # one-line/two-line sizeHint feedback loop in the project header.
            # The sidebar viewport width is independent of the caption.
            width=pages.contentsRect().width()-44
            if width>=100 and obj.fontMetrics().horizontalAdvance(desired)>width:
                lines=[];line=''
                for word in desired.replace('\n',' ').split():
                    candidate=(line+' '+word).strip()
                    if line and obj.fontMetrics().horizontalAdvance(candidate)>width:lines.append(line);line=word
                    else:line=candidate
                if line:lines.append(line)
                desired='\n'.join(lines)
        obj.setProperty('_ui_display_'+key,desired)
        if desired!=current:setter(desired)
    def refresh(self):
        if self.busy:return
        self.busy=True
        try:
            seen=set();objects=[]
            for r in list(self.roots):
                for candidate in [r]+r.findChildren(QWidget):
                    cid=id(candidate)
                    if cid not in seen:seen.add(cid);objects.append(candidate)
            for obj in objects:
                if obj.property('_ui_skip'):continue
                if isinstance(obj,(QLabel,QAbstractButton)):self.field(obj,'text',obj.text,obj.setText)
                if isinstance(obj,QDateEdit) and obj.calendarWidget():obj.calendarWidget().setLocale(QLocale({'zh':'zh_CN'}.get(self.code,self.code)))
                if isinstance(obj,QLineEdit):self.field(obj,'placeholder',obj.placeholderText,obj.setPlaceholderText)
                if obj.toolTip():self.field(obj,'tooltip',obj.toolTip,obj.setToolTip)
                if obj.isWindow() and obj.windowTitle():self.field(obj,'title',obj.windowTitle,obj.setWindowTitle)
                if isinstance(obj,InterfaceComboBox):
                    self.field(obj,'combo_placeholder',obj.placeholderText,obj.setPlaceholderText)
                    blocked=obj.blockSignals(True)
                    for i in range(obj.count()):
                        desired=text(obj.itemText(i),self.code)
                        if QComboBox.itemText(obj,i)!=desired:QComboBox.setItemText(obj,i,desired)
                    obj.blockSignals(blocked)
                if isinstance(obj,InterfaceTabWidget):
                    blocked=obj.blockSignals(True)
                    for i in range(obj.count()):
                        desired=text(obj.tabText(i),self.code)
                        if QTabWidget.tabText(obj,i)!=desired:QTabWidget.setTabText(obj,i,desired)
                    obj.blockSignals(blocked)
                if isinstance(obj,QTableView):obj.horizontalHeader().viewport().update()
                if isinstance(obj,QTreeWidget):
                    for i in range(obj.columnCount()):
                        cell=obj.headerItem();source=cell.data(i,ROLE)
                        if source is None:source=canonical(cell.text(i));cell.setData(i,ROLE,source)
                        if cell.text(i)!=text(source,self.code):cell.setText(i,text(source,self.code))
                if isinstance(obj,QTableWidget):
                    for i in range(obj.columnCount()):
                        cell=obj.horizontalHeaderItem(i)
                        if cell:
                            source=cell.data(ROLE)
                            if source is None:source=canonical(cell.text());cell.setData(ROLE,source)
                            desired=text(source,self.code)
                            if cell.text()!=desired:cell.setText(desired)
            seen_actions=set()
            for r in list(self.roots):
                for action in r.findChildren(QAction):
                    aid=id(action)
                    if aid not in seen_actions:seen_actions.add(aid);self.field(action,'text',action.text,action.setText)
        except RuntimeError:pass
        finally:self.busy=False

class FlowLayout(QLayout):
    def __init__(self):super().__init__();self.items=[];self.setContentsMargins(0,0,0,0);self.setSpacing(7)
    def addItem(self,item):self.items.append(item)
    def count(self):return len(self.items)
    def itemAt(self,index):return self.items[index] if 0<=index<len(self.items) else None
    def takeAt(self,index):return self.items.pop(index) if 0<=index<len(self.items) else None
    def expandingDirections(self):return Qt.Horizontal
    def hasHeightForWidth(self):return True
    def heightForWidth(self,width):return self.arrange(QRect(0,0,width,0),True)
    def sizeHint(self):return self.minimumSize()
    def minimumSize(self):return QSize(0,max((i.minimumSize().height() for i in self.items),default=0))
    def setGeometry(self,rect):super().setGeometry(rect);self.arrange(rect,False)
    def arrange(self,rect,test):
        rows=[];row=[];used=0
        for item in self.items:
            size=item.sizeHint();extra=self.spacing() if row else 0
            if row and used+extra+size.width()>rect.width():rows.append(row);row=[];used=0;extra=0
            row.append((item,size));used+=extra+size.width()
        if row:rows.append(row)
        y=rect.y()
        for row in rows:
            total=sum(size.width() for item,size in row)+self.spacing()*(len(row)-1);x=max(rect.x(),rect.right()+1-total);height=max(size.height() for item,size in row)
            for item,size in row:
                if not test:item.setGeometry(QRect(QPoint(x,y),size))
                x+=size.width()+self.spacing()
            y+=height+self.spacing()
        return max(0,y-rect.y()-self.spacing())
