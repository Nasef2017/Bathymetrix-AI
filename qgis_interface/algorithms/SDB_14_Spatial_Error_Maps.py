import os
import time
import warnings

from qgis.PyQt.QtCore import QVariant
from qgis.PyQt.QtGui import QColor
from qgis.core import (
    QgsProcessingAlgorithm,
    QgsProcessingParameterVectorLayer,
    QgsProcessingParameterField,
    QgsProcessingParameterRasterLayer,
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
    QgsGeometry,
    QgsPointXY,
    QgsRasterLayer,
    QgsColorRampShader,
    QgsRasterShader,
    QgsSingleBandPseudoColorRenderer,
)

try:
    from Bathymetrix_AI.infrastructure.logging import log_module_completion
except (ImportError, ValueError):
    from infrastructure.logging import log_module_completion

warnings.filterwarnings("ignore")


class SpatialErrorMapGenerator(QgsProcessingAlgorithm):
    """
    Generates grid-aligned Spatial Signed Error (SDB - MBES) and Absolute Error
    GeoTIFFs (with symmetric Blue-White-Red QML styles), point shapefile, and
    a 300 DPI comparison figure for Before vs. After correction.
    """

    INPUT_MBES_PTS = "INPUT_MBES_PTS"
    FIELD_MBES_DEPTH = "FIELD_MBES_DEPTH"
    INPUT_P3_MAP = "INPUT_P3_MAP"
    INPUT_P4_MAP = "INPUT_P4_MAP"
    COLOR_LIMIT_M = "COLOR_LIMIT_M"
    OUTPUT_FOLDER = "OUTPUT_FOLDER"

    def name(self):
        return "sdb_spatial_error_maps"

    def displayName(self):
        return "4.3 Spatial Error Map Generator (Before vs. After)"

    def group(self):
        return "4. Post-Processing & Dynamics"

    def groupId(self):
        return "post_dynamics"

    def createInstance(self):
        return SpatialErrorMapGenerator()

    def shortHelpString(self):
        return """
        <h3>Bathymetrix-AI: Spatial Error Map Generator</h3>
        <p>Aligns MBES ground truth points directly onto the SDB raster grid and generates:</p>
        <ul>
            <li><b>Spatial_Signed_Error_Before.tif</b> &amp; <b>Spatial_Signed_Error_After.tif</b> (<code>SDB − MBES</code>) with a symmetric diverging <b>Blue–White(0)–Red</b> QML style.</li>
            <li><b>Spatial_Abs_Error_Before.tif</b> &amp; <b>Spatial_Abs_Error_After.tif</b> (<code>|SDB − MBES|</code>).</li>
            <li><b>MBES_Spatial_Error_Points.shp</b> (point-by-point residuals).</li>
            <li><b>Fig_Spatial_Error_Maps.png</b> (300 DPI side-by-side comparison).</li>
        </ul>
        """

    def helpString(self):
        return self.shortHelpString()

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterVectorLayer(
                self.INPUT_MBES_PTS, "📉 [1] MBES Ground Truth Points (Full or Selected Zones)"
            )
        )
        self.addParameter(
            QgsProcessingParameterField(
                self.FIELD_MBES_DEPTH,
                "📉 [2] MBES Depth Field",
                defaultValue="Final_Leve",
                parentLayerParameterName=self.INPUT_MBES_PTS,
                type=QgsProcessingParameterField.Numeric,
            )
        )
        self.addParameter(
            QgsProcessingParameterRasterLayer(
                self.INPUT_P3_MAP, "🗺️ [3] SDB Map — Before Correction (Phase 03 / Aggregated)"
            )
        )
        self.addParameter(
            QgsProcessingParameterRasterLayer(
                self.INPUT_P4_MAP,
                "🗺️ [4] SDB Map — After Correction (Phase 04) [Optional]",
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.COLOR_LIMIT_M,
                "🎨 [5] Symmetric Colorbar Limit ± (meters, 0 = Auto 98th percentile)",
                type=QgsProcessingParameterNumber.Double,
                defaultValue=2.0,
                minValue=0.0,
                maxValue=20.0,
            )
        )
        self.addParameter(
            QgsProcessingParameterFolderDestination(
                self.OUTPUT_FOLDER, "📁 [6] Output Folder"
            )
        )

    @staticmethod
    def _extract_points(layer, depth_field, target_crs):
        import numpy as np
        xs, ys, zs = [], [], []
        src_crs = layer.crs()
        xform = None
        if src_crs.isValid() and target_crs.isValid() and src_crs != target_crs:
            xform = QgsCoordinateTransform(src_crs, target_crs, QgsProject.instance())
        for feat in layer.getFeatures():
            val = feat[depth_field]
            if val is None or str(val).strip() == "":
                continue
            try:
                z = float(val)
            except (TypeError, ValueError):
                continue
            if np.isnan(z):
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
        return np.array(xs, dtype=float), np.array(ys, dtype=float), np.array(zs, dtype=float)

    @staticmethod
    def _save_diverging_qml(tif_path, vmax):
        """Save a symmetric Blue-White(0)-Red QML style for Signed Error rasters."""
        qml_path = os.path.splitext(tif_path)[0] + ".qml"
        try:
            rl = QgsRasterLayer(tif_path, "err")
            if not rl.isValid():
                return
            shader = QgsRasterShader()
            ramp = QgsColorRampShader()
            ramp.setColorRampType(QgsColorRampShader.Interpolated)
            items = [
                QgsColorRampShader.ColorRampItem(-vmax, QColor(33, 102, 172), f"{-vmax:.2f}"),
                QgsColorRampShader.ColorRampItem(-vmax * 0.5, QColor(146, 197, 222), f"{-vmax*0.5:.2f}"),
                QgsColorRampShader.ColorRampItem(0.0, QColor(247, 247, 247), "0.00"),
                QgsColorRampShader.ColorRampItem(vmax * 0.5, QColor(244, 165, 130), f"+{vmax*0.5:.2f}"),
                QgsColorRampShader.ColorRampItem(vmax, QColor(178, 24, 43), f"+{vmax:.2f}"),
            ]
            ramp.setColorRampItemList(items)
            shader.setRasterShaderFunction(ramp)
            renderer = QgsSingleBandPseudoColorRenderer(rl.dataProvider(), 1, shader)
            rl.setRenderer(renderer)
            rl.saveNamedStyle(qml_path)
        except Exception:
            pass

    def processAlgorithm(self, parameters, context, feedback):
        try:
            from ...infrastructure.dependency_manager import require_dependencies
        except (ImportError, ValueError):
            from infrastructure.dependency_manager import require_dependencies
        require_dependencies(
            ["numpy", "rasterio", "scipy", "matplotlib"],
            algorithm_name=self.displayName(),
        )
        import numpy as np
        import rasterio
        from rasterio.warp import transform as warp_transform
        from scipy.spatial import cKDTree
        from scipy.interpolate import griddata
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        import matplotlib.ticker as mticker

        start_time = time.time()
        mbes_layer = self.parameterAsVectorLayer(parameters, self.INPUT_MBES_PTS, context)
        mbes_field = self.parameterAsString(parameters, self.FIELD_MBES_DEPTH, context)
        p3_layer = self.parameterAsRasterLayer(parameters, self.INPUT_P3_MAP, context)
        p4_layer = self.parameterAsRasterLayer(parameters, self.INPUT_P4_MAP, context)
        color_limit = self.parameterAsDouble(parameters, self.COLOR_LIMIT_M, context)
        out_folder = self.parameterAsString(parameters, self.OUTPUT_FOLDER, context)

        if not mbes_layer or not mbes_layer.isValid():
            raise QgsProcessingException("Invalid MBES Points layer.")
        if not p3_layer or not p3_layer.isValid():
            raise QgsProcessingException("Invalid Before-Correction SDB raster.")

        os.makedirs(out_folder, exist_ok=True)
        log_path = os.path.join(out_folder, "Spatial_Error_Map_Log.txt")

        p3_path = p3_layer.source()
        has_p4 = p4_layer is not None and p4_layer.isValid()
        p4_path = p4_layer.source() if has_p4 else None

        with rasterio.open(p3_path) as src3:
            p3_arr = src3.read(1).astype(np.float32)
            prof = src3.profile.copy()
            nodata3 = src3.nodata if src3.nodata is not None else -9999.0
            h, w = src3.height, src3.width
            transform = src3.transform
            r_crs_wkt = src3.crs.to_wkt() if src3.crs else p3_layer.crs().toWkt()
            px_res = float(abs(transform.a))

        r_crs = QgsCoordinateReferenceSystem(r_crs_wkt)
        mx, my, mz = self._extract_points(mbes_layer, mbes_field, r_crs)
        if len(mx) < 10:
            raise QgsProcessingException("Too few valid MBES points.")

        # Restrict grid interpolation to bounding box of MBES points for speed
        rows_pts, cols_pts = rasterio.transform.rowcol(transform, mx, my)
        rows_pts = np.asarray(rows_pts)
        cols_pts = np.asarray(cols_pts)
        r_min = max(0, int(np.min(rows_pts)) - 3)
        r_max = min(h, int(np.max(rows_pts)) + 4)
        c_min = max(0, int(np.min(cols_pts)) - 3)
        c_max = min(w, int(np.max(cols_pts)) + 4)

        rr, cc = np.meshgrid(np.arange(r_min, r_max), np.arange(c_min, c_max), indexing="ij")
        gx, gy = rasterio.transform.xy(transform, rr.ravel(), cc.ravel())
        gx = np.asarray(gx, dtype=float).reshape(rr.shape)
        gy = np.asarray(gy, dtype=float).reshape(rr.shape)

        feedback.pushInfo("Interpolating MBES reference mesh aligned to SDB pixels...")
        z_sub = griddata((mx, my), mz, (gx, gy), method="linear")
        tree = cKDTree(np.column_stack((mx, my)))
        dists, _ = tree.query(np.column_stack((gx.ravel(), gy.ravel())), k=1)
        z_sub[dists.reshape(gx.shape) > (2.0 * px_res)] = np.nan

        mbes_grid = np.full((h, w), np.nan, dtype=np.float32)
        mbes_grid[r_min:r_max, c_min:c_max] = z_sub.astype(np.float32)

        prof_out = prof.copy()
        prof_out.update(count=1, dtype="float32", nodata=-9999.0)

        mesh_tif = os.path.join(out_folder, "MBES_Mesh.tif")
        with rasterio.open(mesh_tif, "w", **prof_out) as dst:
            dst.write(np.where(np.isfinite(mbes_grid), mbes_grid, -9999.0).astype("float32"), 1)

        # Compute Before-Correction Signed & Abs Error
        valid3 = np.isfinite(mbes_grid) & np.isfinite(p3_arr) & (p3_arr != nodata3) & (p3_arr != -9999.0)
        err3_grid = np.full((h, w), np.nan, dtype=np.float32)
        err3_grid[valid3] = p3_arr[valid3] - mbes_grid[valid3]

        err3_tif = os.path.join(out_folder, "Spatial_Signed_Error_Before.tif")
        abs3_tif = os.path.join(out_folder, "Spatial_Abs_Error_Before.tif")
        with rasterio.open(err3_tif, "w", **prof_out) as dst:
            dst.write(np.where(valid3, err3_grid, -9999.0).astype("float32"), 1)
        with rasterio.open(abs3_tif, "w", **prof_out) as dst:
            dst.write(np.where(valid3, np.abs(err3_grid), -9999.0).astype("float32"), 1)

        # Compute After-Correction Signed & Abs Error (if provided)
        err4_grid = None
        valid4 = None
        err4_tif = None
        abs4_tif = None
        if has_p4:
            with rasterio.open(p4_path) as src4:
                p4_arr = src4.read(1).astype(np.float32)
                nodata4 = src4.nodata if src4.nodata is not None else -9999.0
            valid4 = np.isfinite(mbes_grid) & np.isfinite(p4_arr) & (p4_arr != nodata4) & (p4_arr != -9999.0)
            err4_grid = np.full((h, w), np.nan, dtype=np.float32)
            err4_grid[valid4] = p4_arr[valid4] - mbes_grid[valid4]

            err4_tif = os.path.join(out_folder, "Spatial_Signed_Error_After.tif")
            abs4_tif = os.path.join(out_folder, "Spatial_Abs_Error_After.tif")
            with rasterio.open(err4_tif, "w", **prof_out) as dst:
                dst.write(np.where(valid4, err4_grid, -9999.0).astype("float32"), 1)
            with rasterio.open(abs4_tif, "w", **prof_out) as dst:
                dst.write(np.where(valid4, np.abs(err4_grid), -9999.0).astype("float32"), 1)

        # Determine symmetric color limit
        if color_limit > 0:
            vmax = float(color_limit)
        else:
            vmax = float(np.percentile(np.abs(err3_grid[valid3]), 98)) if np.any(valid3) else 2.0
            vmax = max(round(vmax, 1), 0.5)

        self._save_diverging_qml(err3_tif, vmax)
        if err4_tif:
            self._save_diverging_qml(err4_tif, vmax)

        # Export MBES Point Shapefile with residuals
        pts_shp = os.path.join(out_folder, "MBES_Spatial_Error_Points.shp")
        pt_lyr = QgsVectorLayer(f"Point?crs={r_crs.authid() or r_crs.toWkt()}", "MBES_Errors", "memory")
        p_pr = pt_lyr.dataProvider()
        p_pr.addAttributes([
            QgsField("MBES_Z", QVariant.Double),
            QgsField("P3_Z", QVariant.Double),
            QgsField("Err_Before", QVariant.Double),
            QgsField("P4_Z", QVariant.Double),
            QgsField("Err_After", QVariant.Double),
        ])
        pt_lyr.updateFields()
        feats = []
        in_grid = (rows_pts >= 0) & (rows_pts < h) & (cols_pts >= 0) & (cols_pts < w)
        for i in np.where(in_grid)[0]:
            rr_i, cc_i = int(rows_pts[i]), int(cols_pts[i])
            if not valid3[rr_i, cc_i]:
                continue
            p3_z = float(p3_arr[rr_i, cc_i])
            e3 = p3_z - float(mz[i])
            if has_p4 and valid4[rr_i, cc_i]:
                p4_z = float(p4_arr[rr_i, cc_i])
                e4 = p4_z - float(mz[i])
            else:
                p4_z, e4 = -9999.0, -9999.0
            f = QgsFeature(pt_lyr.fields())
            f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(float(mx[i]), float(my[i]))))
            f.setAttributes([round(float(mz[i]), 3), round(p3_z, 3), round(e3, 3), round(p4_z, 3), round(e4, 3)])
            feats.append(f)
        p_pr.addFeatures(feats)
        save_opts = QgsVectorFileWriter.SaveVectorOptions()
        save_opts.driverName = "ESRI Shapefile"
        QgsVectorFileWriter.writeAsVectorFormatV3(pt_lyr, pts_shp, context.transformContext(), save_opts)

        # Generate 300 DPI Side-by-Side Figure in WGS 84 (Lat/Long)
        fig_path = os.path.join(out_folder, "Fig_Spatial_Error_Maps.png")
        try:
            lon_flat, lat_flat = warp_transform(r_crs_wkt, "EPSG:4326", gx.ravel().tolist(), gy.ravel().tolist())
            lon_grid = np.asarray(lon_flat, dtype=float).reshape(gx.shape)
            lat_grid = np.asarray(lat_flat, dtype=float).reshape(gy.shape)
            x_label, y_label = "Longitude (°)", "Latitude (°)"
            is_geographic_plot = True
        except Exception:
            lon_grid, lat_grid = gx, gy
            x_label, y_label = "Easting (m)", "Northing (m)"
            is_geographic_plot = False

        n_panels = 2 if has_p4 else 1
        fig, axes = plt.subplots(1, n_panels, figsize=(7.2 * n_panels + 1.0, 6.0), sharey=True)
        if n_panels == 1:
            axes = [axes]

        im = axes[0].pcolormesh(
            lon_grid, lat_grid,
            np.ma.masked_invalid(err3_grid[r_min:r_max, c_min:c_max]),
            cmap="RdBu_r", vmin=-vmax, vmax=vmax, shading="auto"
        )
        rmse3 = float(np.sqrt(np.mean(err3_grid[valid3] ** 2))) if np.any(valid3) else np.nan
        bias3 = float(np.mean(err3_grid[valid3])) if np.any(valid3) else np.nan
        axes[0].set_title(f"(a) Before Correction\nRMSE = {rmse3:.3f} m | Bias = {bias3:+.3f} m", fontsize=11.5, fontweight="bold")
        axes[0].set_xlabel(x_label, fontsize=10, fontweight="bold")
        axes[0].set_ylabel(y_label, fontsize=10, fontweight="bold")
        axes[0].grid(True, linestyle=":", alpha=0.4)

        if has_p4:
            im = axes[1].pcolormesh(
                lon_grid, lat_grid,
                np.ma.masked_invalid(err4_grid[r_min:r_max, c_min:c_max]),
                cmap="RdBu_r", vmin=-vmax, vmax=vmax, shading="auto"
            )
            rmse4 = float(np.sqrt(np.mean(err4_grid[valid4] ** 2))) if np.any(valid4) else np.nan
            bias4 = float(np.mean(err4_grid[valid4])) if np.any(valid4) else np.nan
            axes[1].set_title(f"(b) After Correction\nRMSE = {rmse4:.3f} m | Bias = {bias4:+.3f} m", fontsize=11.5, fontweight="bold")
            axes[1].set_xlabel(x_label, fontsize=10, fontweight="bold")
            axes[1].grid(True, linestyle=":", alpha=0.4)

        if is_geographic_plot:
            mean_lat = float(np.nanmean(lat_grid))
            aspect_geo = 1.0 / max(np.cos(np.radians(mean_lat)), 0.1)
            for ax in axes:
                ax.set_aspect(aspect_geo)
                ax.xaxis.set_major_formatter(mticker.FormatStrFormatter("%.3f°"))
                ax.yaxis.set_major_formatter(mticker.FormatStrFormatter("%.3f°"))
                ax.xaxis.set_major_locator(mticker.MaxNLocator(5))
                ax.yaxis.set_major_locator(mticker.MaxNLocator(5))

        cbar = fig.colorbar(im, ax=axes, shrink=0.82, pad=0.02)
        cbar.set_label("Signed Depth Error (SDB − MBES, m)", fontsize=10.5, fontweight="bold")
        plt.savefig(fig_path, dpi=300, bbox_inches="tight")
        plt.close(fig)

        elapsed = time.time() - start_time
        mins, secs = int(elapsed // 60), int(elapsed % 60)
        try:
            log_module_completion(
                module_title=f"Spatial Error Map Generator (Elapsed: {mins}m {secs}s)",
                out_dir=out_folder,
                primary_files={
                    "Signed Error Before TIF": err3_tif,
                    "Signed Error After TIF": err4_tif,
                    "Error Points Shapefile": pts_shp,
                    "Spatial Error Figure PNG": fig_path,
                },
                log_path=log_path,
                feedback=feedback,
            )
        except Exception:
            pass

        feedback.setProgress(100)
        return {
            "OUTPUT_FOLDER": out_folder,
            "ERR_BEFORE_TIF": err3_tif,
            "ERR_AFTER_TIF": err4_tif,
            "FIGURE_PNG": fig_path,
        }

    def createCustomParametersWidget(self, parent=None):
        try:
            from ..execution_dialog import create_controllable_dialog
        except (ImportError, ValueError):
            from qgis_interface.execution_dialog import create_controllable_dialog
        return create_controllable_dialog(self, parent)
