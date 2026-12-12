"""
2.4 ICESat-2 Vertical Datum Alignment (EGM2008 -> Local Datum)
Matches ICESat-2 ATL24 (ortho_h referenced to EGM2008) against MBES / Reference
points in any Local Vertical Datum (e.g., LAT, Chart Datum, Local MSL),
computes the mean vertical datum offset, exports ATL24_Aligned.shp,
5m depth-band agreement metrics (CSV/XLSX/PNG), and longest-track profile + mesh.
"""
import os
import time
import warnings

from qgis.PyQt.QtCore import QVariant
from qgis.core import (
    QgsProcessingAlgorithm,
    QgsProcessingParameterVectorLayer,
    QgsProcessingParameterField,
    QgsProcessingParameterNumber,
    QgsProcessingParameterFolderDestination,
    QgsProcessingException,
    QgsCoordinateTransform,
    QgsCoordinateReferenceSystem,
    QgsProject,
    QgsVectorLayer,
    QgsVectorFileWriter,
    QgsFeature,
    QgsField,
    QgsFields,
    QgsGeometry,
    QgsPointXY,
)

try:
    from Bathymetrix_AI.infrastructure.logging import log_module_completion
except (ImportError, ValueError):
    from infrastructure.logging import log_module_completion

warnings.filterwarnings("ignore")


class ICESat2DatumAlignment(QgsProcessingAlgorithm):
    INPUT_MBES_PTS = "INPUT_MBES_PTS"
    FIELD_MBES_DEPTH = "FIELD_MBES_DEPTH"
    INPUT_ATL24_PTS = "INPUT_ATL24_PTS"
    FIELD_ATL24_DEPTH = "FIELD_ATL24_DEPTH"
    FIELD_TRACK_ID = "FIELD_TRACK_ID"
    MAX_MATCH_DIST_M = "MAX_MATCH_DIST_M"
    BIN_WIDTH_M = "BIN_WIDTH_M"
    GRID_RES_M = "GRID_RES_M"
    OUTPUT_FOLDER = "OUTPUT_FOLDER"

    def name(self):
        return "sdb_icesat2_datum_alignment"

    def displayName(self):
        return "2.3 ICESat-2 Vertical Datum Alignment (EGM2008 -> Local Datum)"

    def group(self):
        return "2. Data Acquisition & Datum"

    def groupId(self):
        return "data_prep"

    def createInstance(self):
        return ICESat2DatumAlignment()

    def shortHelpString(self):
        return (
            "<h3>ICESat-2 ATL24 Vertical Datum Alignment (EGM2008 → Local Datum)</h3>"
            "<p>Aligns ICESat-2 ATL24 <code>ortho_h</code> seabed elevations (referenced to <b>EGM2008</b>) "
            "to any <b>Local Vertical Datum</b> (such as <b>LAT</b>, Chart Datum, or Local MSL) "
            "represented by your reference MBES survey points by computing the empirical mean vertical offset at matched locations.</p>"
            "<ul>"
            "<li><b>Outputs:</b> <code>ATL24_Aligned.shp</code> (with <code>orig_z</code> &amp; <code>aligned_z</code> in your Local Datum), "
            "5 m depth-band metrics (CSV/PNG, plus optional XLSX when <code>openpyxl</code> is installed), longest-track comparison profile (PNG/CSV), "
            "<code>ATL24_Longest_Track_Line.shp</code>, and <code>MBES_Mesh.tif</code>.</li>"
            "</ul>"
        )

    def helpString(self):
        return self.shortHelpString()

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterVectorLayer(self.INPUT_MBES_PTS, "🔵 [1] MBES Reference Points (Local Datum — e.g. LAT / CD / MSL)"))
        self.addParameter(QgsProcessingParameterField(self.FIELD_MBES_DEPTH, "📏 [2] MBES Depth/Elevation Field", defaultValue="Final_Leve", parentLayerParameterName=self.INPUT_MBES_PTS, type=QgsProcessingParameterField.Numeric))
        self.addParameter(QgsProcessingParameterVectorLayer(self.INPUT_ATL24_PTS, "🛰️ [3] ICESat-2 ATL24 Points (ortho_h rel. to EGM2008)"))
        self.addParameter(QgsProcessingParameterField(self.FIELD_ATL24_DEPTH, "📏 [4] ATL24 Elevation Field (ortho_h / EGM2008)", defaultValue="ortho_h", parentLayerParameterName=self.INPUT_ATL24_PTS, type=QgsProcessingParameterField.Numeric))
        self.addParameter(QgsProcessingParameterField(self.FIELD_TRACK_ID, "🛤️ [5] ATL24 Track/RGT Field [Optional]", parentLayerParameterName=self.INPUT_ATL24_PTS, optional=True))
        self.addParameter(QgsProcessingParameterNumber(self.MAX_MATCH_DIST_M, "📐 [6] Max Spatial Matching Distance (m)", type=QgsProcessingParameterNumber.Double, defaultValue=10.0, minValue=1.0, maxValue=200.0))
        self.addParameter(QgsProcessingParameterNumber(self.BIN_WIDTH_M, "📊 [7] Depth Bin Width (m)", type=QgsProcessingParameterNumber.Double, defaultValue=5.0, minValue=1.0, maxValue=50.0))
        self.addParameter(QgsProcessingParameterNumber(self.GRID_RES_M, "🗺️ [8] MBES Mesh Resolution (m)", type=QgsProcessingParameterNumber.Double, defaultValue=10.0, minValue=1.0, maxValue=100.0))
        self.addParameter(QgsProcessingParameterFolderDestination(self.OUTPUT_FOLDER, "📁 [9] Output Folder"))

    @staticmethod
    def _get_metric_crs(layer):
        crs = layer.crs()
        if crs.isValid() and not crs.isGeographic():
            return crs
        ext = layer.extent()
        cx, cy = 0.5 * (ext.xMinimum() + ext.xMaximum()), 0.5 * (ext.yMinimum() + ext.yMaximum())
        zone = int((cx + 180.0) // 6.0) + 1
        return QgsCoordinateReferenceSystem(f"EPSG:{(32600 + zone) if cy >= 0 else (32700 + zone)}")

    @staticmethod
    def _extract_pts(layer, depth_fld, target_crs, track_fld=None):
        import numpy as np
        xs, ys, zs, trks = [], [], [], []
        src_crs = layer.crs()
        xform = QgsCoordinateTransform(src_crs, target_crs, QgsProject.instance()) if (src_crs.isValid() and target_crs.isValid() and src_crs != target_crs) else None
        for feat in layer.getFeatures():
            val = feat[depth_fld]
            if val is None or str(val).strip() == "":
                continue
            try:
                z = float(val)
            except (TypeError, ValueError):
                continue
            if not np.isfinite(z) or z == -9999.0:
                continue
            geom = feat.geometry()
            if geom is None or geom.isEmpty():
                continue
            pt = geom.asMultiPoint()[0] if geom.isMultipart() else geom.asPoint()
            if xform is not None:
                pt = xform.transform(pt)
            xs.append(pt.x())
            ys.append(pt.y())
            zs.append(z)
            trks.append(str(feat[track_fld]) if (track_fld and feat[track_fld] is not None) else "Track_1")
        return np.array(xs, float), np.array(ys, float), np.array(zs, float), np.array(trks, object)

    @staticmethod
    def _metrics(yt, yp):
        import numpy as np
        from sklearn.metrics import r2_score
        n = len(yt)
        if n == 0:
            return dict(N=0, R2=np.nan, RMSE=np.nan, MAE=np.nan, Bias=np.nan, wMAPE=np.nan)
        d = yp - yt
        denom = float(np.sum(np.abs(yt)))
        return dict(
            N=n,
            R2=float(r2_score(yt, yp)) if (n >= 2 and np.var(yt) > 1e-12) else np.nan,
            RMSE=float(np.sqrt(np.mean(d ** 2))),
            MAE=float(np.mean(np.abs(d))),
            Bias=float(np.mean(d)),
            wMAPE=float(100.0 * np.sum(np.abs(d)) / denom) if denom > 1e-9 else np.nan,
        )

    def processAlgorithm(self, parameters, context, feedback):
        try:
            from ...infrastructure.dependency_manager import require_dependencies
        except (ImportError, ValueError):
            from infrastructure.dependency_manager import require_dependencies
        require_dependencies(
            ["numpy", "pandas", "rasterio", "scipy", "scikit-learn", "matplotlib"],
            algorithm_name=self.displayName(),
        )
        import numpy as np
        import pandas as pd
        import rasterio
        from rasterio.transform import from_origin
        from scipy.spatial import cKDTree
        from scipy.interpolate import griddata
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        t0 = time.time()
        mbes_lyr = self.parameterAsVectorLayer(parameters, self.INPUT_MBES_PTS, context)
        mbes_fld = self.parameterAsString(parameters, self.FIELD_MBES_DEPTH, context)
        atl_lyr = self.parameterAsVectorLayer(parameters, self.INPUT_ATL24_PTS, context)
        atl_fld = self.parameterAsString(parameters, self.FIELD_ATL24_DEPTH, context)
        trk_fld = self.parameterAsString(parameters, self.FIELD_TRACK_ID, context) or None
        max_dist = self.parameterAsDouble(parameters, self.MAX_MATCH_DIST_M, context)
        bin_w = self.parameterAsDouble(parameters, self.BIN_WIDTH_M, context)
        grid_res = self.parameterAsDouble(parameters, self.GRID_RES_M, context)
        out_dir = self.parameterAsString(parameters, self.OUTPUT_FOLDER, context)
        os.makedirs(out_dir, exist_ok=True)

        metric_crs = self._get_metric_crs(mbes_lyr)
        mx, my, mz, _ = self._extract_pts(mbes_lyr, mbes_fld, metric_crs)
        ax, ay, az, atrk = self._extract_pts(atl_lyr, atl_fld, metric_crs, trk_fld)
        if len(mx) < 5 or len(ax) < 5:
            raise QgsProcessingException("Insufficient valid MBES or ATL24 points.")

        tree = cKDTree(np.column_stack((mx, my)))
        dists, idxs = tree.query(np.column_stack((ax, ay)), k=1)
        m_mask = dists <= max_dist
        if not np.any(m_mask):
            raise QgsProcessingException(f"No ATL24 points within {max_dist:.1f} m of MBES.")

        offset = float(np.mean(mz[idxs[m_mask]] - az[m_mask]))
        feedback.pushInfo(f"Matched {int(np.sum(m_mask))} pairs | Mean Vertical Datum Offset (Local Datum Reference - ATL24 EGM2008) = {offset:+.4f} m")

        # 1. Export ATL24_Aligned.shp
        aligned_shp = os.path.join(out_dir, "ATL24_Aligned.shp")
        fields = QgsFields()
        for f in atl_lyr.fields():
            fields.append(f)
        for fn in ["orig_z", "aligned_z"]:
            if fields.indexOf(fn) == -1:
                fields.append(QgsField(fn, QVariant.Double))
        mem = QgsVectorLayer(f"Point?crs={atl_lyr.crs().authid() or atl_lyr.crs().toWkt()}", "atl_aligned", "memory")
        pr = mem.dataProvider()
        pr.addAttributes(fields.toList())
        mem.updateFields()
        o_i, a_i = mem.fields().indexOf("orig_z"), mem.fields().indexOf("aligned_z")
        feats = []
        for ft in atl_lyr.getFeatures():
            try:
                z = float(ft[atl_fld])
            except Exception:
                continue
            if not np.isfinite(z) or z == -9999.0:
                continue
            nf = QgsFeature(mem.fields())
            nf.setGeometry(ft.geometry())
            attrs = list(ft.attributes())
            while len(attrs) < mem.fields().count():
                attrs.append(None)
            attrs[o_i], attrs[a_i] = round(z, 4), round(z + offset, 4)
            nf.setAttributes(attrs)
            feats.append(nf)
        pr.addFeatures(feats)
        opts = QgsVectorFileWriter.SaveVectorOptions()
        opts.driverName = "ESRI Shapefile"
        QgsVectorFileWriter.writeAsVectorFormatV3(mem, aligned_shp, context.transformContext(), opts)

        # 2. 5m Depth-Band Metrics (Before vs After)
        mz_m, ab_m, aa_m = mz[idxs[m_mask]], az[m_mask], az[m_mask] + offset
        abs_d = np.abs(mz_m)
        edges = np.arange(0.0, float(np.ceil(np.max(abs_d) / bin_w) * bin_w) + bin_w * 0.5, bin_w)
        rows = []
        for i in range(len(edges) - 1):
            lo, hi = float(edges[i]), float(edges[i + 1])
            bm = (abs_d >= lo) & (abs_d <= hi) if i == len(edges) - 2 else (abs_d >= lo) & (abs_d < hi)
            if not np.any(bm):
                continue
            mb, ma = self._metrics(mz_m[bm], ab_m[bm]), self._metrics(mz_m[bm], aa_m[bm])
            rows.append({
                "Depth_Range_m": f"{lo:g}-{hi:g} m", "N": mb["N"],
                "R2_Before": round(mb["R2"], 4), "RMSE_Before_m": round(mb["RMSE"], 4), "MAE_Before_m": round(mb["MAE"], 4), "Bias_Before_m": round(mb["Bias"], 4), "wMAPE_Before_pct": round(mb["wMAPE"], 2),
                "R2_After": round(ma["R2"], 4), "RMSE_After_m": round(ma["RMSE"], 4), "MAE_After_m": round(ma["MAE"], 4), "Bias_After_m": round(ma["Bias"], 4), "wMAPE_After_pct": round(ma["wMAPE"], 2),
            })
        mb_all, ma_all = self._metrics(mz_m, ab_m), self._metrics(mz_m, aa_m)
        rows.append({
            "Depth_Range_m": "Overall", "N": mb_all["N"],
            "R2_Before": round(mb_all["R2"], 4), "RMSE_Before_m": round(mb_all["RMSE"], 4), "MAE_Before_m": round(mb_all["MAE"], 4), "Bias_Before_m": round(mb_all["Bias"], 4), "wMAPE_Before_pct": round(mb_all["wMAPE"], 2),
            "R2_After": round(ma_all["R2"], 4), "RMSE_After_m": round(ma_all["RMSE"], 4), "MAE_After_m": round(ma_all["MAE"], 4), "Bias_After_m": round(ma_all["Bias"], 4), "wMAPE_After_pct": round(ma_all["wMAPE"], 2),
        })
        df_db = pd.DataFrame(rows)
        csv_db = os.path.join(out_dir, "ATL24_MBES_DepthBand_Metrics.csv")
        df_db.to_csv(csv_db, index=False)
        try:
            df_db.to_excel(os.path.join(out_dir, "ATL24_MBES_DepthBand_Metrics.xlsx"), index=False)
        except Exception:
            pass

        # 3. MBES Mesh & Longest Track Profile
        xmin, xmax = float(np.min(mx)), float(np.max(mx))
        ymin, ymax = float(np.min(my)), float(np.max(my))
        cols_n = max(2, int(np.ceil((xmax - xmin) / grid_res)))
        rows_n = max(2, int(np.ceil((ymax - ymin) / grid_res)))
        gx, gy = np.meshgrid(xmin + (np.arange(cols_n) + 0.5) * grid_res, ymax - (np.arange(rows_n) + 0.5) * grid_res)
        mesh_z = griddata((mx, my), mz, (gx, gy), method="linear")
        gdists, _ = tree.query(np.column_stack((gx.ravel(), gy.ravel())), k=1)
        mesh_z[gdists.reshape(gx.shape) > 2.0 * grid_res] = np.nan
        mesh_tif = os.path.join(out_dir, "MBES_Mesh.tif")
        with rasterio.open(mesh_tif, "w", driver="GTiff", height=rows_n, width=cols_n, count=1, dtype="float32", crs=metric_crs.authid() or metric_crs.toWkt(), transform=from_origin(xmin, ymax, grid_res, grid_res), nodata=-9999.0) as dst:
            dst.write(np.where(np.isfinite(mesh_z), mesh_z, -9999.0).astype("float32"), 1)

        # Longest overlapping track
        matched_trks = atrk[m_mask]
        best_trk = max(np.unique(matched_trks), key=lambda t: int(np.sum(matched_trks == t)))
        t_idx = np.where(m_mask & (atrk == best_trk))[0]
        tx, ty, tz_al, tz_mb = ax[t_idx], ay[t_idx], az[t_idx] + offset, mz[idxs[t_idx]]
        order = np.argsort(ty)
        tx, ty, tz_al, tz_mb = tx[order], ty[order], tz_al[order], tz_mb[order]
        dist_along = np.concatenate([[0.0], np.cumsum(np.hypot(np.diff(tx), np.diff(ty)))])

        fig_prof = os.path.join(out_dir, "Fig_ATL24_vs_MBES_Track_Profile.png")
        fig, axp = plt.subplots(figsize=(11, 4.8))
        axp.plot(dist_along, tz_mb, color="#1f4e78", linewidth=2.2, label="MBES Mesh Profile")
        axp.plot(dist_along, tz_al, color="#d95f02", linewidth=1.6, marker="o", markersize=3.5, label=f"ATL24 Aligned ({best_trk})")
        axp.set_xlabel("Distance Along Track (m)", fontweight="bold")
        axp.set_ylabel("Depth / Elevation (m)", fontweight="bold")
        axp.set_title(f"ICESat-2 ATL24 Longest Track vs. MBES Profile (Shift = {offset:+.4f} m)", fontweight="bold")
        axp.grid(True, linestyle=":", alpha=0.5)
        axp.legend()
        plt.tight_layout()
        plt.savefig(fig_prof, dpi=300, bbox_inches="tight")
        plt.close(fig)

        # Track Shapefile
        line_shp = os.path.join(out_dir, "ATL24_Longest_Track_Line.shp")
        l_lyr = QgsVectorLayer(f"LineString?crs={metric_crs.authid() or metric_crs.toWkt()}", "track_line", "memory")
        l_pr = l_lyr.dataProvider()
        l_pr.addAttributes([QgsField("Track_ID", QVariant.String), QgsField("Length_m", QVariant.Double)])
        l_lyr.updateFields()
        lf = QgsFeature(l_lyr.fields())
        lf.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(float(x), float(y)) for x, y in zip(tx, ty)]))
        lf.setAttributes([str(best_trk), round(float(dist_along[-1]), 2)])
        l_pr.addFeatures([lf])
        QgsVectorFileWriter.writeAsVectorFormatV3(l_lyr, line_shp, context.transformContext(), opts)

        feedback.pushInfo(f"✓ ICESat-2 Datum Alignment completed in {time.time() - t0:.1f}s")
        feedback.setProgress(100)
        return {"OUTPUT_FOLDER": out_dir, "ATL24_ALIGNED_SHP": aligned_shp, "DEPTHBAND_CSV": csv_db, "PROFILE_PNG": fig_prof}

    def createCustomParametersWidget(self, parent=None):
        try:
            from ..execution_dialog import create_controllable_dialog
        except (ImportError, ValueError):
            from qgis_interface.execution_dialog import create_controllable_dialog
        return create_controllable_dialog(self, parent)
