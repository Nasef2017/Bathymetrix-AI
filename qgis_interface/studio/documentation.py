"""Native, offline Docs; no WebEngine, authentication or scientific execution."""
from pathlib import Path
from .qt_compat import (QApplication,QDialog,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,
    QTextBrowser,QListWidget,QLineEdit,QComboBox,QFileDialog,QMessageBox,QDesktopServices)
from ...core.reference_library import DOCS_ROOT,references,citation,bibtex,references_markdown,short_label

PAGES=[('Start here','Studio_Guide.md'),('Tutorial','Tutorial_Guide.md'),('Install and compatibility','Compatibility.md'),('Scientific workflow','Studio_Scientific_Protocol.md'),
       ('Studio, Toolbox and paper','Protocol_Differences.md'),('Connections and data','Connections_and_Data.md'),
       ('Outputs, Materials and cache','Outputs_and_Cache.md'),('Validation and limitations','Validation_and_Limitations.md'),
       ('Key References','Key_References.md'),('How to Cite','How_to_Cite.md'),
       ('Changes in this update','Documentation_Changes.md'),
       ('Imagery downloader','Sentinel2_Downloader_Technical_Documentation.md'),
       ('SlideRule sign-in','SlideRule_Authentication_Guide.md'),
       ('Surface cleaning notes','Bathymetric_Surface_Cleaning_Methodology.md')]

class DocumentationDialog(QDialog):
    def __init__(self,parent=None):
        super().__init__(parent)
        self.setWindowTitle('Bathymetrix-AI Studio — Docs and key references');self.resize(1050,720)
        self.setProperty('_ui_skip',True)
        self.records=references();self.page='';layout=QVBoxLayout(self)
        layout.addWidget(QLabel('Bathymetrix-AI Studio | User guide and scientific references'))
        row=QHBoxLayout();self.navigation=QListWidget();self.navigation.setMaximumWidth(245)
        for title,name in PAGES:self.navigation.addItem(title)
        row.addWidget(self.navigation);body=QVBoxLayout()
        self.search=QLineEdit();self.search.setPlaceholderText('Find a reference by author, method, data source or use');body.addWidget(self.search)
        self.reference_choice=QComboBox();self.reference_choice.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon);self.reference_choice.setMinimumContentsLength(30);body.addWidget(self.reference_choice)
        self.browser=QTextBrowser();self.browser.setOpenLinks(False);self.browser.anchorClicked.connect(self.open_link);body.addWidget(self.browser,1)
        row.addLayout(body,1);layout.addLayout(row,1)
        buttons=QHBoxLayout();self.copy_button=QPushButton('Copy selected citation');self.copy_button.clicked.connect(self.copy_citation);buttons.addWidget(self.copy_button)
        self.export_button=QPushButton('Export displayed references (.bib)…');self.export_button.clicked.connect(self.export_bibtex);buttons.addWidget(self.export_button)
        self.export_one_button=QPushButton('Export selected citation (.bib)…');self.export_one_button.clicked.connect(lambda:self.export_bibtex(selected=True));buttons.addWidget(self.export_one_button)
        buttons.addStretch();close=QPushButton('Close');close.clicked.connect(self.accept);buttons.addWidget(close);layout.addLayout(buttons)
        self.navigation.currentRowChanged.connect(self.show_page);self.search.textChanged.connect(self.filter_references)
        self.navigation.setCurrentRow(0)

    def show_page(self,index):
        if not 0<=index<len(PAGES):return
        self.page=PAGES[index][1];is_refs=self.page=='Key_References.md'
        for widget in (self.search,self.reference_choice,self.copy_button,self.export_button,self.export_one_button):widget.setVisible(is_refs)
        if is_refs:self.filter_references()
        else:self.browser.setMarkdown((DOCS_ROOT/self.page).read_text(encoding='utf-8'))

    def filter_references(self,*args):
        query=self.search.text().strip().casefold()
        self.filtered=[record for record in self.records if query in ' '.join(str(record.get(k,'')) for k in ('id','author','title','category','used_in','doi')).casefold()]
        self.reference_choice.clear()
        for record in self.filtered:self.reference_choice.addItem(short_label(record)+' — '+record['title'],record['id'])
        available=bool(self.filtered)
        for button in (self.copy_button,self.export_button,self.export_one_button):button.setEnabled(available)
        if self.page=='Key_References.md':self.browser.setMarkdown(references_markdown(self.filtered) if available else '# Key References\n\nNo references match this search.')

    def selected_record(self):
        key=self.reference_choice.currentData()
        return next((record for record in self.filtered if record['id']==key),None)

    def copy_citation(self):
        record=self.selected_record()
        if record:QApplication.clipboard().setText(citation(record))

    def export_bibtex(self,*args,selected=False):
        records=([self.selected_record()] if selected else self.filtered)
        records=[record for record in records if record]
        if not records:return
        name='Bathymetrix_AI_'+(records[0]['id'] if selected else 'References')+'.bib'
        path,_=QFileDialog.getSaveFileName(self,'Export references',name,'BibTeX (*.bib)')
        if path:
            try:Path(path).write_text(bibtex(records),encoding='utf-8')
            except OSError as error:QMessageBox.warning(self,'Export references',str(error))

    def open_link(self,url):
        if url.scheme() in ('https','http'):QDesktopServices.openUrl(url);return
        if not url.scheme():
            name=Path(url.path()).name
            for index,(_,filename) in enumerate(PAGES):
                if filename==name:self.navigation.setCurrentRow(index);return

def show_docs(parent):
    dialog=getattr(parent,'_docs_dialog',None)
    if dialog is None:
        dialog=DocumentationDialog(parent);parent._docs_dialog=dialog
    dialog.show();dialog.raise_();dialog.activateWindow();return dialog
