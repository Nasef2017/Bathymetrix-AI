"""Local product identity;no network requests or scientific side effects."""
from pathlib import Path
from urllib.parse import quote
from .qt_compat import Qt,QTimer,QUrl
from .qt_compat import QIcon,QPixmap,QDesktopServices
from .qt_compat import QDialog,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QSplashScreen,QTextBrowser
ROOT=Path(__file__).parent/'resources'/'brand'
EMAIL='eng.m.nasef2017@gmail.com'
PLUGIN_ROOT=Path(__file__).resolve().parents[2]
ICON=PLUGIN_ROOT/'icon.png'
def configure(app):
    app.setWindowIcon(QIcon(str(ICON)))
def splash(app):
    view=QSplashScreen(QPixmap(str(ICON)).scaledToWidth(180,Qt.SmoothTransformation))
    view.setWindowFlag(Qt.WindowStaysOnTopHint,True);view.show();app.processEvents();return view
def contact(subject):QDesktopServices.openUrl(QUrl('mailto:'+EMAIL+'?subject='+quote(subject)))
def document(parent,name,title,folder=None):
    dialog=QDialog(parent);dialog.setWindowTitle(title);dialog.resize(800,680);layout=QVBoxLayout(dialog)
    view=QTextBrowser();view.setMarkdown(((Path(folder) if folder else ROOT)/name).read_text(encoding='utf-8'));view.setOpenExternalLinks(True);layout.addWidget(view)
    close=QPushButton('Close');close.clicked.connect(dialog.accept);layout.addWidget(close);parent._brand_document=dialog
    if hasattr(parent,'ui_localizer'):parent.ui_localizer.refresh()
    dialog.show();return dialog
def about(parent):
    from . import __version__
    from .documentation import show_docs
    dialog=QDialog(parent);dialog.setWindowTitle('About Bathymetrix-AI Studio');dialog.resize(640,470);layout=QVBoxLayout(dialog)
    logo=QLabel();logo.setPixmap(QPixmap(str(ICON)).scaledToWidth(160,Qt.SmoothTransformation));layout.addWidget(logo)
    layout.addWidget(QLabel('Bathymetrix-AI Studio '+__version__));layout.addWidget(QLabel('Mohamed Aly Nasef'))
    label=QLabel('Scientific use and exports are free.');label.setWordWrap(True);layout.addWidget(label)
    label=QLabel('See the plugin license and notices for source and third-party terms.');label.setWordWrap(True);layout.addWidget(label)
    email=QLabel('<a href="mailto:'+EMAIL+'">'+EMAIL+'</a>');email.setOpenExternalLinks(True);layout.addWidget(email)
    for caption,action in [('Docs and key references',lambda:show_docs(parent)),('License',lambda:document(parent,'LICENSE','License',PLUGIN_ROOT)),('Enterprise services',lambda:contact('Bathymetrix-AI Studio enquiry')),('Become a partner',lambda:contact('Bathymetrix-AI Studio partnership enquiry'))]:
        button=QPushButton(caption);button.clicked.connect(action);layout.addWidget(button)
    close=QPushButton('Close');close.clicked.connect(dialog.accept);layout.addWidget(close)
    parent._about_dialog=dialog
    if hasattr(parent,'ui_localizer'):parent.ui_localizer.refresh()
    dialog.show();return dialog
