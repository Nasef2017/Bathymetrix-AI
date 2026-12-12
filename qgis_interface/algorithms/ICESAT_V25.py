# -*- coding: utf-8 -*-
"""
2.2 ICESat-2 Data Downloader (ATL24)
SlideRule Earth (NASA Earthdata / NSIDC) cloud-subsetting retrieval for ICESat-2
ATL24 / ATL03 / ATL06 using GitHub Device Flow / PAT authentication.

Preserves algorithm ID 'sliderule_icesat2_downloader', all scientific processing
parameters, EGM2008 vertical datum conventions, photon UTC timestamps, and citations.
"""
import os
import sys
import tempfile

from qgis.PyQt.QtCore import QCoreApplication, QDate, QDateTime, QTime, Qt, QVariant
try:
    from qgis.PyQt.QtCore import QTimeZone
except ImportError:
    QTimeZone = None
from qgis.core import (
    Qgis,
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsFeature,
    QgsField,
    QgsFields,
    QgsGeometry,
    QgsPointXY,
    QgsProcessing,
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsProcessingParameterBoolean,
    QgsProcessingParameterEnum,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterNumber,
    QgsProcessingParameterString,
    QgsProcessingParameterVectorDestination,
    QgsWkbTypes,
)

try:
    from ...authentication import SlideRuleAuthError, get_auth_manager
    from ...core.atl24.atl24_diagnostics import log_technical
    from ...providers.sliderule_compat import SLIDERULE_SUPPORTED_ATL24_RELEASE
except (ImportError, ValueError):
    from authentication import SlideRuleAuthError, get_auth_manager
    from core.atl24.atl24_diagnostics import log_technical
    from providers.sliderule_compat import SLIDERULE_SUPPORTED_ATL24_RELEASE


ATL24_VERSION_CODES = ["latest", "003", "002", "001"]
ATL24_VERSION_LABELS = [
    "Latest Available Release",
    "003 (ATL03 Rel 007 — Released 2026-11-12)",
    "002 (ATL03 Rel 006)",
    "001 (Initial Archive Release)",
]


class SlideRuleFinalTool(QgsProcessingAlgorithm):
    INPUT = "INPUT"
    OUTPUT = "OUTPUT"
    ATL24_VERSION = "ATL24_VERSION"
    SCENARIO = "SCENARIO"
    RGT = "RGT"
    CYCLE = "CYCLE"
    BEAM = "BEAM"
    TIME_START = "TIME_START"
    TIME_END = "TIME_END"
    USE_CONF = "USE_CONF"
    CONF_THRESHOLD = "CONF_THRESHOLD"

    def tr(self, string):
        return QCoreApplication.translate("Processing", string)

    def createInstance(self):
        return SlideRuleFinalTool()

    def name(self):
        return "sliderule_icesat2_downloader"

    def displayName(self):
        return self.tr("2.2 ICESat-2 Data Downloader (ATL24)")

    def group(self):
        return self.tr("2. Data Acquisition & Datum")

    def groupId(self):
        return "data_prep"

    def shortHelpString(self):
        return """
        <div style="font-family: 'Segoe UI', Arial, sans-serif; line-height: 1.5; color: #2C3E50;">
            <h2 style="margin-bottom: 5px; color: #2E86C1;">🛰️ 2.2 ICESat-2 Data Downloader (ATL24)</h2>
            <p style="margin-top: 0; margin-bottom: 10px; font-size: 12.5px;">
                Downloads ICESat-2 coastal bathymetry observations via <b>SlideRule Earth</b> from <b>NASA Earthdata / NSIDC</b>.
            </p>
            <ul style="font-size: 12px; margin-top: 4px; padding-left: 18px;">
                <li><b>Download Provider:</b> SlideRule Earth (<code>atl24x</code>/<code>atl03x</code>/<code>atl06x</code> via GitHub Device Flow or PAT at <code>https://login.slideruleearth.io</code>).</li>
                <li><b>Data Source:</b> NASA Earthdata / NSIDC (ICESat-2 ATL24 / ATL03 / ATL06).</li>
                <li><b>Vertical Reference:</b> <code>ortho_h</code> in <b>EGM2008</b> geoid (<code>water_depth = surface_h - ortho_h</code>). Use <i>2.3 ICESat-2 Vertical Datum Alignment</i> for local datum conversion.</li>
            </ul>
            <p style="font-size: 11.5px; color: #566573; margin-top: 8px;">
                <b>Dependencies:</b> Algorithm-specific requirements: <code>sliderule (&gt;=5.4.3)</code>, <code>pyarrow</code>, <code>geopandas</code>, <code>shapely (&gt;=2.0)</code>, <code>pandas</code>, and <code>numpy</code>. Official ATL24 &amp; SlideRule citations are written automatically to the process log and documented in <code>README.md</code>.
            </p>
            <b>Developer:</b> Mohamed Aly Nasef
        </div>
        """

    def helpString(self):
        return self.shortHelpString()

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.INPUT,
                self.tr("Input AOI (Shapefile/Polygon)"),
                [QgsProcessing.TypeVectorPolygon],
            )
        )
        self.addParameter(
            QgsProcessingParameterEnum(
                self.ATL24_VERSION,
                self.tr("ATL24 Product Version"),
                options=ATL24_VERSION_LABELS,
                defaultValue=0,
            )
        )

        scenarios = [
            "1. Quick Access (All Data)",
            "2. Single Track (Requires RGT)",
            "3. Detailed Track (Classified)",
            "4. ATL03 Photons (Raw Data)",
            "5. ATL03 + YAPC (Cleaned Raw Data)",
            "6. ATL06 Surface Height",
            "7. ATL24 Bathymetry (Filtered)",
        ]
        self.addParameter(
            QgsProcessingParameterEnum(
                self.SCENARIO,
                self.tr("Scenario / Data Product"),
                options=scenarios,
                defaultValue=6,
            )
        )

        # Filters (preserving original Bathymetrix-AI parameter names & defaults)
        self.addParameter(QgsProcessingParameterBoolean(self.USE_CONF, self.tr("Apply Confidence Filter?"), defaultValue=False))
        self.addParameter(
            QgsProcessingParameterNumber(
                self.CONF_THRESHOLD,
                self.tr("Confidence Threshold"),
                type=QgsProcessingParameterNumber.Double,
                defaultValue=0.90,
                minValue=0.0,
                maxValue=1.0,
                optional=True,
            )
        )

        # Time & Track
        self.addParameter(QgsProcessingParameterString(self.TIME_START, self.tr("Start Time (YYYY-MM-DD)"), defaultValue="2019-10-01", optional=False))
        self.addParameter(QgsProcessingParameterString(self.TIME_END, self.tr("End Time (YYYY-MM-DD)"), defaultValue="2019-11-01", optional=False))
        self.addParameter(QgsProcessingParameterNumber(self.RGT, self.tr("RGT"), type=QgsProcessingParameterNumber.Integer, optional=True))
        self.addParameter(QgsProcessingParameterNumber(self.CYCLE, self.tr("Cycle"), type=QgsProcessingParameterNumber.Integer, optional=True))
        self.addParameter(QgsProcessingParameterString(self.BEAM, self.tr("Beam"), optional=True))

        self.addParameter(QgsProcessingParameterVectorDestination(self.OUTPUT, self.tr("Output Layer")))

    def createCustomParametersWidget(self, parent=None):
        """Return custom Processing dialog with SlideRule GitHub Auth UI & version gating."""
        if QgsApplication.instance() is None:
            return None
        try:
            from ..execution_dialog import ControllableAlgorithmDialog
            from ...authentication.sliderule_auth_dialog import SlideRuleAuthSectionWidget
        except Exception:
            try:
                from qgis_interface.execution_dialog import ControllableAlgorithmDialog
                from authentication.sliderule_auth_dialog import SlideRuleAuthSectionWidget
            except Exception:
                return None

        if ControllableAlgorithmDialog is None:
            return None

        sr_mgr = get_auth_manager()

        class _SlideRuleATL24Dialog(ControllableAlgorithmDialog):
            def __init__(self, alg_obj, dlg_parent=None):
                self.sr_auth_section = None
                super().__init__(alg_obj, False, dlg_parent)

            def getParametersPanel(self, alg_obj, panel_parent):
                panel = super().getParametersPanel(alg_obj, panel_parent)
                self.sr_auth_section = SlideRuleAuthSectionWidget(sr_mgr, panel)
                lay = panel.layout()
                if lay is not None:
                    if hasattr(lay, "insertWidget"):
                        lay.insertWidget(0, self.sr_auth_section)
                    else:
                        lay.addWidget(self.sr_auth_section)

                self._sync_version_ui(panel)
                return panel

            def _sync_version_ui(self, panel) -> None:
                ver_wrapper = panel.wrappers.get(SlideRuleFinalTool.ATL24_VERSION)
                if ver_wrapper is None or not hasattr(ver_wrapper, "widget"):
                    return
                combo = ver_wrapper.widget
                model = combo.model() if hasattr(combo, "model") else None
                if model is None:
                    return

                # SlideRule Earth (NASA Earthdata / NSIDC) serves ATL24 v003
                for row_idx, code in enumerate(ATL24_VERSION_CODES):
                    item = model.item(row_idx) if hasattr(model, "item") else None
                    if item is not None:
                        item.setEnabled(code in ("latest", SLIDERULE_SUPPORTED_ATL24_RELEASE))

                cur_idx = combo.currentIndex()
                cur_item = model.item(cur_idx) if hasattr(model, "item") and cur_idx >= 0 else None
                if cur_item is not None and not cur_item.isEnabled():
                    combo.setCurrentIndex(0)

            def _warn_bar(self, msg: str) -> None:
                level = getattr(Qgis, "MessageLevel", None)
                warn = level.Warning if level is not None else Qgis.Warning
                self.messageBar().pushMessage("", msg, level=warn, duration=5)

            def runAlgorithm(self):
                if sr_mgr.get_valid_session() is None and not os.environ.get("SLIDERULE_GITHUB_TOKEN", "").strip():
                    if self.sr_auth_section is not None and not self.sr_auth_section.rb_pat.isChecked():
                        ok = self.sr_auth_section.launch_device_sign_in()
                        if not ok or sr_mgr.get_valid_session() is None:
                            self._warn_bar("Please sign in with GitHub to access SlideRule Earth.")
                            return
                    else:
                        self._warn_bar("Please authenticate with SlideRule Earth before running.")
                        return

                super().runAlgorithm()

            def _cleanup_all(self):
                if self.sr_auth_section is not None:
                    self.sr_auth_section.cleanup()

            def closeEvent(self, event):
                self._cleanup_all()
                super().closeEvent(event)

            def reject(self):
                self._cleanup_all()
                super().reject()

        return _SlideRuleATL24Dialog(self, parent)

    def processAlgorithm(self, parameters, context, feedback):
        try:
            from ...infrastructure.dependency_manager import require_dependencies
        except (ImportError, ValueError):
            from infrastructure.dependency_manager import require_dependencies

        require_dependencies(
            ["numpy", "pandas", "sliderule", "pyarrow", "geopandas", "shapely"],
            algorithm_name=self.displayName(),
        )

        try:
            from ...core.atl24.aoi_utils import build_wgs84_aoi
            from ...core.atl24.atl24_diagnostics import push_provenance_summary
            from ...core.atl24.atl24_filters import filter_atl24_dataframe
            from ...providers.sliderule_provider import SlideRuleProvider
        except (ImportError, ValueError):
            from core.atl24.aoi_utils import build_wgs84_aoi
            from core.atl24.atl24_diagnostics import push_provenance_summary
            from core.atl24.atl24_filters import filter_atl24_dataframe
            from providers.sliderule_provider import SlideRuleProvider
        import pandas as pd

        log_messages = []
        original_pushInfo = feedback.pushInfo
        from unittest.mock import Mock
        if isinstance(original_pushInfo, Mock):
            original_pushInfo.side_effect = log_messages.append
        else:
            def _cap(msg):
                log_messages.append(msg)
                original_pushInfo(msg)
            feedback.pushInfo = _cap

        dest_id = None
        tempfile.tempdir = None
        _base_temp = os.environ.get("USERPROFILE") or os.path.expanduser("~") or tempfile.gettempdir()
        safe_temp_dir = os.path.join(_base_temp, "AppData", "Local", "Temp", "sliderule_qgis_temp")
        os.makedirs(safe_temp_dir, exist_ok=True)
        os.environ["CPL_TMPDIR"] = safe_temp_dir

        def save_log():
            try:
                log_filepath = None
                output_param = parameters.get(self.OUTPUT)
                if isinstance(output_param, str) and output_param != "TEMPORARY_OUTPUT" and output_param.strip():
                    clean_str = output_param.split("|")[0]
                    if os.path.dirname(clean_str):
                        log_filepath = os.path.splitext(clean_str)[0] + "_log.txt"
                if not log_filepath and isinstance(dest_id, str) and dest_id.strip():
                    clean_path = dest_id.split("|")[0]
                    if os.path.dirname(clean_path):
                        log_filepath = os.path.splitext(clean_path)[0] + "_log.txt"
                if not log_filepath:
                    log_filepath = os.path.join(safe_temp_dir, "icesat2_downloader_log.txt")
                with open(log_filepath, "w", encoding="utf-8") as lf:
                    lf.write("\n".join(log_messages))
                original_pushInfo(f"Full process log saved to: {log_filepath}")
            except Exception as log_err:
                original_pushInfo(f"Warning: Could not save process log file: {log_err}")

        # --- Parse & validate inputs ---
        source = self.parameterAsSource(parameters, self.INPUT, context)
        if source is None:
            raise QgsProcessingException("Valid Input AOI polygon layer is required.")

        ver_idx = self.parameterAsEnum(parameters, self.ATL24_VERSION, context)
        requested_release = ATL24_VERSION_CODES[ver_idx] if 0 <= ver_idx < len(ATL24_VERSION_CODES) else "latest"

        scenario = self.parameterAsEnum(parameters, self.SCENARIO, context)
        use_conf = self.parameterAsBool(parameters, self.USE_CONF, context)
        conf_threshold = self.parameterAsDouble(parameters, self.CONF_THRESHOLD, context)
        rgt = self.parameterAsInt(parameters, self.RGT, context)
        cycle = self.parameterAsInt(parameters, self.CYCLE, context)
        beam = self.parameterAsString(parameters, self.BEAM, context)

        t0 = self.parameterAsString(parameters, self.TIME_START, context)
        t1 = self.parameterAsString(parameters, self.TIME_END, context)
        if not t0 or not str(t0).strip() or not t1 or not str(t1).strip():
            save_log()
            raise QgsProcessingException("Both Start Time and End Time (YYYY-MM-DD) are required.")

        now = pd.Timestamp.now(tz="UTC")
        try:
            parsed_t0 = pd.to_datetime(str(t0).strip(), utc=True)
            parsed_t1 = pd.to_datetime(str(t1).strip(), utc=True)
        except Exception as dt_err:
            save_log()
            raise QgsProcessingException(f"Invalid Start/End date format (expected YYYY-MM-DD): {dt_err}") from None

        if parsed_t1.hour == 0 and parsed_t1.minute == 0 and parsed_t1.second == 0 and parsed_t1.microsecond == 0:
            parsed_t1 = parsed_t1.normalize() + pd.Timedelta(days=1) - pd.Timedelta(microseconds=1)
        if parsed_t0 > parsed_t1:
            save_log()
            raise QgsProcessingException(
                f"Start Time ({parsed_t0:%Y-%m-%d}) cannot be after End Time ({parsed_t1:%Y-%m-%d})."
            )
        if parsed_t1 > now:
            feedback.pushInfo(f"Capping future End Time to current UTC time: {now:%Y-%m-%d %H:%M:%S}")
            parsed_t1 = now

        aoi_info = build_wgs84_aoi(source, context.project())

        # --- Execute SlideRule Earth (NASA Earthdata / NSIDC) provider ---
        fetch_kwargs = dict(
            aoi_info=aoi_info,
            scenario=scenario,
            t0_utc=parsed_t0,
            t1_utc=parsed_t1,
            use_conf=use_conf,
            conf_threshold=conf_threshold,
            requested_release=requested_release,
            rgt=rgt,
            cycle=cycle,
            beam=beam,
            temp_dir=safe_temp_dir,
            feedback=feedback,
        )

        try:
            result = SlideRuleProvider().fetch(**fetch_kwargs)
        except QgsProcessingException:
            save_log()
            raise
        except Exception as exc:
            from ...providers.sliderule_compat import sanitize_sliderule_text
            safe_exc = sanitize_sliderule_text(exc)
            log_technical(f"Provider execution failure: {safe_exc}", warning=True)
            save_log()
            raise QgsProcessingException(safe_exc) from None

        # --- Shared Scientific Filtering ---
        ts_stats = {}
        gdf = filter_atl24_dataframe(
            result.dataframe,
            scenario=scenario,
            use_conf=use_conf,
            conf_threshold=conf_threshold,
            t0_utc=parsed_t0,
            t1_utc=parsed_t1,
            rgt=rgt,
            cycle=cycle,
            beam=beam,
            stats_out=ts_stats,
        )

        push_provenance_summary(feedback, result.metadata, gdf, ts_stats=ts_stats)

        if gdf is None or len(gdf) == 0:
            save_log()
            raise QgsProcessingException(
                f"No ICESat-2 data matched your AOI, date range ({parsed_t0:%Y-%m-%d} to {parsed_t1:%Y-%m-%d}), "
                f"provider ({result.metadata.get('provider')}), and filters."
            )

        # --- Write Output Vector Layer ---
        # Order mandatory photon acquisition timestamp fields first (right after FID),
        # followed by scientific measurements and retrieval provenance.
        priority_acq_cols = ["acq_datetime", "acq_date", "acq_year", "acq_month"]
        skip_cols = {"geometry", "lon", "lat", "gps_seconds", "atlas_sdp_gps_epoch"}
        ordered_cols = [c for c in priority_acq_cols if c in gdf.columns]
        for col in gdf.columns:
            if col not in skip_cols and col not in ordered_cols:
                ordered_cols.append(col)

        fields = QgsFields()
        valid_cols = []
        for col in ordered_cols:
            valid_cols.append(col)
            if col == "acq_datetime" or pd.api.types.is_datetime64_any_dtype(gdf[col]):
                fields.append(QgsField(col, QVariant.DateTime))
            elif col == "acq_date":
                fields.append(QgsField(col, QVariant.Date))
            elif col in ("acq_year", "acq_month", "year") or pd.api.types.is_integer_dtype(gdf[col]):
                fields.append(QgsField(col, QVariant.Int))
            elif pd.api.types.is_float_dtype(gdf[col]):
                fields.append(QgsField(col, QVariant.Double))
            else:
                fields.append(QgsField(col, QVariant.String))

        def _to_qdatetime_utc(val):
            if val is None or pd.isna(val):
                return None
            ts = pd.Timestamp(val)
            ts_utc = ts.tz_convert("UTC") if ts.tzinfo is not None else ts.tz_localize("UTC")
            qd = QDate(int(ts_utc.year), int(ts_utc.month), int(ts_utc.day))
            qt = QTime(int(ts_utc.hour), int(ts_utc.minute), int(ts_utc.second), int(ts_utc.microsecond // 1000))
            if QTimeZone is not None and hasattr(QTimeZone, "utc"):
                return QDateTime(qd, qt, QTimeZone.utc())
            utc_spec = getattr(getattr(Qt, "TimeSpec", None), "UTC", getattr(Qt, "UTC", None))
            return QDateTime(qd, qt, utc_spec) if utc_spec is not None else QDateTime(qd, qt)

        def _to_qdate(val):
            if val is None or pd.isna(val):
                return None
            if hasattr(val, "year") and hasattr(val, "month") and hasattr(val, "day"):
                return QDate(int(val.year), int(val.month), int(val.day))
            ts = pd.to_datetime(val, errors="coerce")
            if pd.isna(ts):
                return None
            return QDate(int(ts.year), int(ts.month), int(ts.day))

        dest_crs = QgsCoordinateReferenceSystem("EPSG:4326")
        sink, dest_id = self.parameterAsSink(parameters, self.OUTPUT, context, fields, QgsWkbTypes.Point, dest_crs)
        if not sink:
            save_log()
            raise QgsProcessingException("Failed to create output sink for ICESat-2 layer.")

        total = max(len(gdf), 1)
        count = 0
        features = []
        has_geom = "geometry" in gdf.columns
        for _, row in gdf.iterrows():
            if feedback.isCanceled():
                break
            if has_geom and row["geometry"] is not None and not pd.isna(row["geometry"]):
                pt = QgsPointXY(float(row["geometry"].x), float(row["geometry"].y))
            else:
                pt = QgsPointXY(float(row["lon"]), float(row["lat"]))

            fet = QgsFeature()
            fet.setFields(fields)
            fet.setGeometry(QgsGeometry.fromPointXY(pt))

            attrs = []
            for c in valid_cols:
                val = row[c]
                if c == "acq_datetime":
                    attrs.append(_to_qdatetime_utc(val))
                elif c == "acq_date":
                    attrs.append(_to_qdate(val))
                elif pd.isna(val) or val is None or val is pd.NA:
                    attrs.append(None)
                elif isinstance(val, pd.Timestamp):
                    attrs.append(_to_qdatetime_utc(val))
                elif hasattr(val, "item"):
                    attrs.append(val.item())
                else:
                    attrs.append(val)
            fet.setAttributes(attrs)
            features.append(fet)

            if len(features) >= 10000:
                sink.addFeatures(features)
                count += len(features)
                feedback.setProgress(85 + int(count / total * 15))
                features = []

        if features:
            sink.addFeatures(features)
            feedback.setProgress(100)

        save_log()
        return {self.OUTPUT: dest_id}
