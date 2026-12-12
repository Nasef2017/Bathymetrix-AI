# -*- coding: utf-8 -*-
"""
qgis_interface/studio/qt_compat.py

PyQt5 / PyQt6 compatibility layer over qgis.PyQt so Bathymetrix-AI Studio
UI components run natively inside QGIS 4 (PyQt6) and QGIS 3 (PyQt5) without
requiring PySide6.
"""

from qgis.PyQt import QtCore, QtGui, QtWidgets
from qgis.PyQt.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QDockWidget,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGraphicsScene,
    QGraphicsView,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLayout,
    QLayoutItem,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QRubberBand,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QSplashScreen,
    QSplitter,
    QStackedWidget,
    QTabWidget,
    QTableView,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QTextEdit,
    QToolButton,
    QToolTip,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)
from qgis.PyQt.QtCore import (
    QAbstractItemModel,
    QAbstractTableModel,
    QBuffer,
    QCoreApplication,
    QDate,
    QEvent,
    QIODevice,
    QLibraryInfo,
    QLocale,
    QMimeData,
    QMarginsF,
    QObject,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QRunnable,
    QSignalBlocker,
    QSize,
    QSizeF,
    QSortFilterProxyModel,
    QThreadPool,
    QTimer,
    QTranslator,
    QUrl,
    Qt,
    pyqtSignal as Signal,
    pyqtSlot as Slot,
)
from qgis.PyQt.QtGui import (
    QColor,
    QDesktopServices,
    QFont,
    QFontDatabase,
    QFontMetrics,
    QGuiApplication,
    QIcon,
    QImage,
    QKeySequence,
    QPageLayout,
    QPageSize,
    QPainter,
    QPainterPath,
    QPalette,
    QPdfWriter,
    QPen,
    QPixmap,
    QTextCursor,
    QTextDocument,
    QTextOption,
)

# Use only the Qt bindings belonging to the host QGIS. Importing a separate
# PyQt6 into a Qt5 process can crash before the native-map fallback is reached.
try:
    from qgis.PyQt.QtSvg import QSvgRenderer
except ImportError:
    QSvgRenderer = None

try:
    from qgis.PyQt.QtSvgWidgets import QGraphicsSvgItem
except ImportError:
    try:
        from qgis.PyQt.QtSvg import QGraphicsSvgItem
    except ImportError:
        QGraphicsSvgItem = None

try:
    from qgis.PyQt.QtGui import QAction
except ImportError:
    from qgis.PyQt.QtWidgets import QAction

try:
    from qgis.PyQt.QtWebChannel import QWebChannel
except (ImportError, OSError):
    QWebChannel = None

try:
    from qgis.PyQt.QtWebEngineWidgets import QWebEngineView
except (ImportError, OSError):
    QWebEngineView = None

try:
    from qgis.PyQt.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings
except (ImportError, OSError):
    try:
        from qgis.PyQt.QtWebEngineWidgets import QWebEnginePage, QWebEngineProfile, QWebEngineSettings
    except (ImportError, OSError):
        QWebEnginePage = QWebEngineProfile = QWebEngineSettings = None


def _alias_enum(cls, enum_name: str, attrs):
    sub = getattr(cls, enum_name, None)
    if sub is None:
        return
    for name in attrs:
        if not hasattr(cls, name) and hasattr(sub, name):
            try:
                setattr(cls, name, getattr(sub, name))
            except Exception:
                pass


def patch_qt_enums() -> None:
    """Attach classic unscoped PySide6/Qt5 enum names onto PyQt6 classes cleanly."""
    _alias_enum(Qt, "AlignmentFlag", ("AlignCenter", "AlignRight", "AlignLeft", "AlignVCenter", "AlignTop", "AlignBottom"))
    _alias_enum(Qt, "ApplicationAttribute", ("AA_ShareOpenGLContexts",))
    _alias_enum(Qt, "SortOrder", ("AscendingOrder", "DescendingOrder"))
    _alias_enum(Qt, "CaseSensitivity", ("CaseInsensitive", "CaseSensitive"))
    _alias_enum(Qt, "CheckState", ("Checked", "Unchecked", "PartiallyChecked"))
    _alias_enum(Qt, "KeyboardModifier", ("ControlModifier", "ShiftModifier", "AltModifier"))
    _alias_enum(Qt, "ContextMenuPolicy", ("CustomContextMenu", "DefaultContextMenu"))
    _alias_enum(Qt, "ItemDataRole", ("DisplayRole", "EditRole", "UserRole", "ToolTipRole"))
    _alias_enum(Qt, "ArrowType", ("DownArrow", "RightArrow", "UpArrow", "LeftArrow", "NoArrow"))
    _alias_enum(Qt, "TextElideMode", ("ElideNone", "ElideRight", "ElideLeft", "ElideMiddle"))
    _alias_enum(Qt, "TransformationMode", ("FastTransformation", "SmoothTransformation"))
    _alias_enum(Qt, "AspectRatioMode", ("KeepAspectRatio", "IgnoreAspectRatio", "KeepAspectRatioByExpanding"))
    _alias_enum(Qt, "Orientation", ("Horizontal", "Vertical"))
    _alias_enum(Qt, "ItemFlag", ("ItemIsDragEnabled", "ItemIsDropEnabled", "ItemIsEditable", "ItemIsEnabled", "ItemIsUserCheckable", "ItemIsSelectable"))
    _alias_enum(
        Qt,
        "Key",
        ("Key_Down", "Key_End", "Key_Home", "Key_Left", "Key_PageDown", "Key_PageUp", "Key_Right", "Key_Up", "Key_Escape", "Key_Return", "Key_Enter"),
    )
    _alias_enum(Qt, "MouseButton", ("LeftButton", "RightButton", "MiddleButton"))
    _alias_enum(Qt, "LayoutDirection", ("LeftToRight", "RightToLeft", "LayoutDirectionAuto"))
    _alias_enum(Qt, "FocusReason", ("MouseFocusReason", "TabFocusReason"))
    _alias_enum(Qt, "DropAction", ("MoveAction", "CopyAction", "IgnoreAction"))
    _alias_enum(Qt, "FillRule", ("OddEvenFill", "WindingFill"))
    _alias_enum(Qt, "TextFormat", ("PlainText", "RichText", "AutoText"))
    _alias_enum(Qt, "CursorShape", ("PointingHandCursor", "ArrowCursor", "CrossCursor", "WaitCursor"))
    _alias_enum(Qt, "PenCapStyle", ("RoundCap", "FlatCap", "SquareCap"))
    _alias_enum(Qt, "ScrollBarPolicy", ("ScrollBarAlwaysOff", "ScrollBarAsNeeded", "ScrollBarAlwaysOn"))
    _alias_enum(Qt, "PenStyle", ("SolidLine", "DashLine", "DotLine", "NoPen"))
    _alias_enum(Qt, "FocusPolicy", ("StrongFocus", "ClickFocus", "NoFocus", "TabFocus"))
    _alias_enum(Qt, "TextInteractionFlag", ("TextSelectableByMouse", "TextBrowserInteraction", "NoTextInteraction"))
    _alias_enum(Qt, "ToolButtonStyle", ("ToolButtonTextBesideIcon", "ToolButtonIconOnly", "ToolButtonTextOnly", "ToolButtonTextUnderIcon"))
    _alias_enum(Qt, "WidgetAttribute", ("WA_DeleteOnClose",))
    _alias_enum(Qt, "WindowType", ("WindowStaysOnTopHint", "Dialog", "Window"))
    _alias_enum(Qt, "GlobalColor", ("white", "black", "transparent", "red", "blue", "green"))

    _alias_enum(QDialog, "DialogCode", ("Accepted", "Rejected"))
    _alias_enum(QFrame, "Shape", ("NoFrame", "StyledPanel", "Box", "Panel", "VLine", "HLine"))
    _alias_enum(QSizePolicy, "Policy", ("Expanding", "Ignored", "Preferred", "Fixed", "Minimum", "Maximum"))
    _alias_enum(QMessageBox, "StandardButton", ("Yes", "No", "Cancel", "Ok"))
    _alias_enum(QMessageBox, "Icon", ("Warning", "Information", "Critical", "Question"))
    _alias_enum(QAbstractItemView, "DragDropMode", ("InternalMove", "NoDragDrop", "DragDrop"))
    _alias_enum(QAbstractItemView, "EditTrigger", ("NoEditTriggers", "DoubleClicked"))
    _alias_enum(QAbstractItemView, "SelectionBehavior", ("SelectRows", "SelectItems"))
    _alias_enum(QHeaderView, "ResizeMode", ("Interactive", "Stretch", "ResizeToContents", "Fixed"))
    _alias_enum(QPainter, "RenderHint", ("Antialiasing", "SmoothPixmapTransform", "TextAntialiasing"))
    _alias_enum(QTextOption, "WrapMode", ("WordWrap", "WrapAnywhere", "NoWrap"))
    _alias_enum(QLibraryInfo, "LibraryPath", ("TranslationsPath",))
    _alias_enum(QPageSize, "PageSizeId", ("A4", "Letter"))
    _alias_enum(QPageLayout, "Unit", ("Millimeter", "Point", "Inch"))
    _alias_enum(QEvent, "Type", ("Show", "Polish", "ChildAdded", "LayoutRequest", "Close", "Resize", "MouseButtonPress"))
    _alias_enum(QLayout, "SizeConstraint", ("SetNoConstraint", "SetDefaultConstraint", "SetFixedSize", "SetMinimumSize", "SetMaximumSize"))
    _alias_enum(QGraphicsView, "DragMode", ("ScrollHandDrag", "RubberBandDrag", "NoDrag"))
    _alias_enum(QGraphicsView, "ViewportAnchor", ("AnchorUnderMouse", "AnchorViewCenter", "NoAnchor"))
    _alias_enum(QRubberBand, "Shape", ("Rectangle", "Line"))
    _alias_enum(QComboBox, "SizeAdjustPolicy", ("AdjustToMinimumContentsLengthWithIcon", "AdjustToContents", "AdjustToContentsOnFirstShow"))
    _alias_enum(QTabWidget, "TabPosition", ("South", "North", "West", "East"))
    _alias_enum(QToolButton, "ToolButtonPopupMode", ("InstantPopup", "MenuButtonPopup", "DelayedPopup"))
    _alias_enum(QImage, "Format", ("Format_ARGB32", "Format_RGBA8888", "Format_RGB888"))
    _alias_enum(QIODevice, "OpenModeFlag", ("WriteOnly", "ReadOnly", "ReadWrite"))
    _alias_enum(QTreeWidget, "SelectionMode", ("ExtendedSelection", "SingleSelection", "MultiSelection", "NoSelection"))
    if QWebEngineSettings is not None:
        _alias_enum(
            QWebEngineSettings,
            "WebAttribute",
            ("JavascriptEnabled", "LocalContentCanAccessFileUrls", "LocalContentCanAccessRemoteUrls"),
        )


patch_qt_enums()

if not hasattr(QDialog, "exec_") and hasattr(QDialog, "exec"):
    QDialog.exec_ = QDialog.exec  # type: ignore
