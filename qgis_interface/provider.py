from qgis.core import QgsProcessingProvider
from qgis.PyQt.QtGui import QIcon
import os

# --- منطقة الاستيراد (IMPORTS) ---


# 1. Master Flow
from .algorithms.SDB_MasterFlow import SDBMasterOrchestrator

# 2. Pre-processing
from .algorithms.SDB_01_Preprocessing import SDBPhase1Preprocessing

# 3. Data Filtering
from .algorithms.SDB_02_Data_Filtering import SDBModule02

# 4. Initial Modeling
from .algorithms.SDB_03_Initial_Modeling import SDBModule03

# 5. Spatial Retraining
from .algorithms.SDB_04_Spatial_Retraining import SDBPhase4Adaptive

# 6. Final Reporting
from .algorithms.SDB_05_Final_Reporting import SDBModule05

# 7. Evaluate Model (Removed)

# 7.5 Sentinel-2 STAC Downloader
from .algorithms.Sentinel2_Downloader import Sentinel2DownloaderAlgorithm

# 8. ICESAT
from .algorithms.ICESAT_V25 import SlideRuleFinalTool

# 9. Tidal Datum
from .algorithms.Tidal_Datum_Converter import TidalDatumConverter

# 9.5 ICESat-2 Vertical Datum Alignment (EGM2008 -> Local Datum)
from .algorithms.SDB_12_ICESat2_Datum_Alignment import ICESat2DatumAlignment

# 10. Temporal Intelligence (Multi-Year System) - REMOVED

# 11. Spatiotemporal Flow
from .algorithms.SDB_Spatiotemporal_Flow import SDBSpatiotemporalFlow

# 11.5 SpatioSpectral Flow
from .algorithms.SDB_SpatioSpectral_Flow import SDBSpatioSpectralFlow

# 12. Coastal Dynamics Analysis
from .algorithms.SDB_06_Coastal_Dynamics import SDBCoastalDynamics

# 13. Post-SpatioSpectral Aggregator & Scenario Benchmark
from .algorithms.SDB_07_SpatioSpectral_Aggregator import PostSpatioSpectralAggregator

# 14. Benthic Habitat Classification (Beta) - REMOVED

# 15. Spatial Error Map Generator
from .algorithms.SDB_14_Spatial_Error_Maps import SpatialErrorMapGenerator

# 16. Bathymetric Surface Cleaning & Spatial Outlier Detection - REMOVED

class SdbProvider(QgsProcessingProvider):

    def __init__(self):
        """Constructor."""
        super().__init__()

    def loadAlgorithms(self, *args, **kwargs):
        """
        هنا يتم تسجيل الأدوات يدوياً.
        لو حدث خطأ هنا، سيعطيك بايثون رسالة واضحة بدلاً من إخفاء الأداة.
        """
        # 1. End-to-End Masterflows
        self.addAlgorithm(SDBMasterOrchestrator())
        self.addAlgorithm(SDBSpatioSpectralFlow())
        self.addAlgorithm(SDBSpatiotemporalFlow())

        # 2. Data Acquisition & Datum
        self.addAlgorithm(Sentinel2DownloaderAlgorithm())
        self.addAlgorithm(SlideRuleFinalTool())
        self.addAlgorithm(ICESat2DatumAlignment())
        self.addAlgorithm(TidalDatumConverter())


        # 3. Step-by-Step Modular Pipeline
        self.addAlgorithm(SDBPhase1Preprocessing())
        self.addAlgorithm(SDBModule02())
        self.addAlgorithm(SDBModule03())
        self.addAlgorithm(SDBPhase4Adaptive())
        self.addAlgorithm(SDBModule05())

        # 4. Post-Processing & Dynamics
        self.addAlgorithm(PostSpatioSpectralAggregator())
        self.addAlgorithm(SDBCoastalDynamics())
        self.addAlgorithm(SpatialErrorMapGenerator())

    def id(self):
        return "sdb_tools"

    def name(self):
        return "Bathymetrix-AI"

    def icon(self):
        return QIcon(
            os.path.join(os.path.dirname(os.path.dirname(__file__)), "icon.png")
        )

    def longName(self):
        return self.name()
