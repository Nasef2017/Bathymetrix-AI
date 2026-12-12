import os
import re
import time
import shutil
import itertools
import warnings

from qgis.core import (
    QgsProcessingAlgorithm,
    QgsProcessingParameterFile,
    QgsProcessingParameterBoolean,
    QgsProcessingParameterVectorLayer,
    QgsProcessingParameterField,
    QgsProcessingParameterNumber,
    QgsProcessingParameterFolderDestination,
    QgsProcessingParameterDefinition,
    QgsProcessingException,
    QgsCoordinateTransform,
    QgsProject,
)
from qgis import processing

try:
    from Bathymetrix_AI.infrastructure.logging import log_module_completion
except (ImportError, ValueError):
    from infrastructure.logging import log_module_completion

warnings.filterwarnings("ignore")


# Exact 28-scenario matrix (S00..S27)
SCENARIO_SPECS = [
    ("S03", ["T1", "T2", "T3", "T4"]),
    ("S04", ["T1", "T2", "T3", "T5"]),
    ("S05", ["T1", "T2", "T4", "T5"]),
    ("S06", ["T1", "T3", "T4", "T5"]),
    ("S07", ["T2", "T3", "T4", "T5"]),
    ("S08", ["T1", "T2", "T3"]),
    ("S09", ["T1", "T2", "T4"]),
    ("S10", ["T1", "T2", "T5"]),
    ("S11", ["T1", "T3", "T4"]),
    ("S12", ["T1", "T3", "T5"]),
    ("S13", ["T1", "T4", "T5"]),
    ("S14", ["T2", "T3", "T4"]),
    ("S15", ["T2", "T3", "T5"]),
    ("S16", ["T2", "T4", "T5"]),
    ("S17", ["T3", "T4", "T5"]),
    ("S18", ["T1", "T2"]),
    ("S19", ["T1", "T3"]),
    ("S20", ["T1", "T4"]),
    ("S21", ["T1", "T5"]),
    ("S22", ["T2", "T3"]),
    ("S23", ["T2", "T4"]),
    ("S24", ["T2", "T5"]),
    ("S25", ["T3", "T4"]),
    ("S26", ["T3", "T5"]),
    ("S27", ["T4", "T5"]),
]


class TemporalScenarioBenchmark(QgsProcessingAlgorithm):
    """
    Runs the full S00-S27 temporal aggregation benchmark on Phase 03 SDB rasters (T1-T5)
    against ground truth validation data (Phase 05 only, no Phase 04).
    """

    INPUT_SDB_FOLDER = "INPUT_SDB_FOLDER"
    INPUT_TEST = "INPUT_TEST"
    FIELD_TEST_DEPTH = "FIELD_TEST_DEPTH"
    OUTPUT_FOLDER = "OUTPUT_FOLDER"

    ENABLE_MAX_DEPTH_FILTER = "ENABLE_MAX_DEPTH_FILTER"
    MAX_DEPTH_THRESHOLD = "MAX_DEPTH_THRESHOLD"
    ENABLE_SLOPE_FILTER = "ENABLE_SLOPE_FILTER"
    SLOPE_THRESHOLD = "SLOPE_THRESHOLD"
    REMOVE_POSITIVES = "REMOVE_POSITIVES"
    EVALUATE_COMMON_POINTS = "EVALUATE_COMMON_POINTS"

    def name(self):
        return "sdb_temporal_scenario_benchmark"

    def displayName(self):
        return "4.2 Temporal Aggregation Scenario Benchmark (S00-S27)"

    def group(self):
        return "4. Post-Processing & Dynamics"

    def groupId(self):
        return "post_processing"

    def createInstance(self):
        return TemporalScenarioBenchmark()

    def shortHelpString(self):
        return """
        <h3>Bathymetrix-AI: Temporal Aggregation Scenario Benchmark (S00–S27)</h3>
        <p>Evaluates Phase 03 SDB rasters (<b>T1–T5</b>) across 28 scenarios (<b>S00–S27</b>) against ground truth validation points (Phase 05 only, without Phase 04):</p>
        <ul>
            <li><b>S00:</b> Best Individual SDB among T1–T5 (lowest RMSE)</li>
            <li><b>S01:</b> T1+T2+T3+T4+T5 using <b>Median</b></li>
            <li><b>S02:</b> T1+T2+T3+T4+T5 using <b>Mean</b></li>
            <li><b>S03–S27:</b> All 4-, 3-, and 2-map combinations using the better method between S01 and S02</li>
        </ul>
        <p>Each scenario is saved in its own folder (<code>S00</code>–<code>S27</code>) with Phase 05 validation outputs, and a master comparison table (<code>Scenario_Comparison_Summary.csv</code>) is generated at the end. Optional Excel (<code>.xlsx</code>) export is produced automatically if <code>openpyxl</code> is installed.</p>
        """

    def helpString(self):
        return self.shortHelpString()

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterFile(
                self.INPUT_SDB_FOLDER,
                "📁 [1] Folder Containing Phase 03 SDB Rasters (T1..T5 .tif)",
                behavior=QgsProcessingParameterFile.Folder,
            )
        )
        self.addParameter(
            QgsProcessingParameterVectorLayer(
                self.INPUT_TEST,
                "📉 [2] Ground Truth Validation Points",
            )
        )
        self.addParameter(
            QgsProcessingParameterField(
                self.FIELD_TEST_DEPTH,
                "📉 [3] Ground Truth Depth Field",
                defaultValue="Final_Leve",
                parentLayerParameterName=self.INPUT_TEST,
                type=QgsProcessingParameterField.Numeric,
            )
        )
        self.addParameter(
            QgsProcessingParameterFolderDestination(
                self.OUTPUT_FOLDER,
                "📁 [4] Output Folder (Will contain S00..S27 & Summary Table)",
            )
        )

        # Cleanup & Evaluation options (Advanced)
        p_common = QgsProcessingParameterBoolean(
            self.EVALUATE_COMMON_POINTS,
            "Also Evaluate All Scenarios on Common Valid Acoustic Points (Intersection)",
            defaultValue=True,
        )
        p_common.setFlags(p_common.flags() | QgsProcessingParameterDefinition.FlagAdvanced)
        self.addParameter(p_common)

        p_slope = QgsProcessingParameterBoolean(
            self.ENABLE_SLOPE_FILTER,
            "Apply Slope Filter (degrees)",
            defaultValue=True,
        )
        p_slope.setFlags(p_slope.flags() | QgsProcessingParameterDefinition.FlagAdvanced)
        self.addParameter(p_slope)

        p_slope_val = QgsProcessingParameterNumber(
            self.SLOPE_THRESHOLD,
            "Slope Threshold (Degrees)",
            type=QgsProcessingParameterNumber.Double,
            defaultValue=35.0,
            minValue=1.0,
            maxValue=89.0,
        )
        p_slope_val.setFlags(p_slope_val.flags() | QgsProcessingParameterDefinition.FlagAdvanced)
        self.addParameter(p_slope_val)

        p_pos = QgsProcessingParameterBoolean(
            self.REMOVE_POSITIVES,
            "Remove Positive Elevations (> 0 m)",
            defaultValue=True,
        )
        p_pos.setFlags(p_pos.flags() | QgsProcessingParameterDefinition.FlagAdvanced)
        self.addParameter(p_pos)

        p_maxd = QgsProcessingParameterBoolean(
            self.ENABLE_MAX_DEPTH_FILTER,
            "Apply Max Depth Filter",
            defaultValue=False,
        )
        p_maxd.setFlags(p_maxd.flags() | QgsProcessingParameterDefinition.FlagAdvanced)
        self.addParameter(p_maxd)

        p_maxd_val = QgsProcessingParameterNumber(
            self.MAX_DEPTH_THRESHOLD,
            "Max Depth Threshold (m)",
            type=QgsProcessingParameterNumber.Double,
            defaultValue=-30.0,
            minValue=-200.0,
            maxValue=0.0,
        )
        p_maxd_val.setFlags(p_maxd_val.flags() | QgsProcessingParameterDefinition.FlagAdvanced)
        self.addParameter(p_maxd_val)

    @staticmethod
    def _discover_t_rasters(folder):
        """Dynamically discover all T1..Tn (or any >=2) SDB .tif/.tiff files in folder."""
        t_map = {}
        files = sorted(
            [
                f for f in os.listdir(folder)
                if os.path.isfile(os.path.join(folder, f))
                and f.lower().endswith((".tif", ".tiff"))
                and not f.startswith("Aggregated_")
            ]
        )
        unmatched = []
        for fname in files:
            m = re.search(r"(?:^|[^a-zA-Z0-9])(T\d+)(?:[^a-zA-Z0-9]|$)", fname, re.IGNORECASE)
            if m:
                key = m.group(1).upper()
                if key not in t_map:
                    t_map[key] = os.path.join(folder, fname)
            else:
                unmatched.append(fname)

        if not t_map and unmatched:
            for idx, fname in enumerate(unmatched, start=1):
                t_map[f"T{idx}"] = os.path.join(folder, fname)
        else:
            # Sort naturally: T1, T2, ..., T10
            t_map = dict(
                sorted(
                    t_map.items(),
                    key=lambda kv: int(re.search(r"\d+", kv[0]).group()) if re.search(r"\d+", kv[0]) else 0,
                )
            )

        if len(t_map) < 2:
            raise QgsProcessingException(
                f"Need at least 2 SDB rasters in folder: {folder}. Found: {list(t_map.keys())}"
            )
        return t_map

    def _apply_cleanup(self, raw_raster, ref_raster, out_dir, prefix, params, context, feedback):
        """Apply optional max-depth, slope, and positive-removal cleanup."""
        try:
            from Bathymetrix_AI.infrastructure.raster_io import (
                clean_depth_map,
                remove_positive_pixels,
                slope_filter_depth,
                write_qml_style,
            )
        except (ImportError, ValueError):
            from infrastructure.raster_io import (
                clean_depth_map,
                remove_positive_pixels,
                slope_filter_depth,
                write_qml_style,
            )
        current = raw_raster
        en_max_d = self.parameterAsBool(params, self.ENABLE_MAX_DEPTH_FILTER, context)
        apply_slope = self.parameterAsBool(params, self.ENABLE_SLOPE_FILTER, context)
        remove_pos = self.parameterAsBool(params, self.REMOVE_POSITIVES, context)

        if en_max_d:
            max_d = self.parameterAsDouble(params, self.MAX_DEPTH_THRESHOLD, context)
            p_clamped = os.path.join(out_dir, f"{prefix}_Cleaned.tif")
            clean_depth_map(current, ref_raster, max_d, p_clamped, context, feedback)
            current = p_clamped

        if apply_slope:
            slope_thresh = self.parameterAsDouble(params, self.SLOPE_THRESHOLD, context)
            p_slope = os.path.join(out_dir, f"{prefix}_SlopeFiltered.tif")
            current = slope_filter_depth(
                current,
                slope_threshold=slope_thresh,
                out_path=p_slope,
                context=context,
                feedback=feedback,
            )

        if remove_pos:
            p_nopos = os.path.join(out_dir, f"{prefix}_NoPositives.tif")
            remove_positive_pixels(current, p_nopos, feedback)
            current = p_nopos

        if os.path.exists(current):
            write_qml_style(current)
        return current

    @staticmethod
    def _sample_raster_at_points(raster_path, test_layer, depth_field):
        """Sample raster values at validation vector points."""
        import numpy as np
        import rasterio
        with rasterio.open(raster_path) as src:
            band = src.read(1)
            nodata = src.nodata if src.nodata is not None else -9999.0
            r_crs = src.crs
            h, w = src.height, src.width

            v_crs_wkt = test_layer.crs().toWkt()
            r_crs_wkt = r_crs.to_wkt() if r_crs else v_crs_wkt
            need_xform = False
            xform = None
            if r_crs:
                from qgis.core import QgsCoordinateReferenceSystem
                r_qgs_crs = QgsCoordinateReferenceSystem(r_crs_wkt)
                if r_qgs_crs.isValid() and test_layer.crs() != r_qgs_crs:
                    need_xform = True
                    xform = QgsCoordinateTransform(
                        test_layer.crs(),
                        r_qgs_crs,
                        QgsProject.instance(),
                    )

            y_true_list = []
            y_pred_list = []
            fid_list = []

            for feat in test_layer.getFeatures():
                val_true = feat[depth_field]
                if val_true is None or str(val_true).strip() == "":
                    continue
                try:
                    z_true = float(val_true)
                except (TypeError, ValueError):
                    continue
                if np.isnan(z_true):
                    continue

                geom = feat.geometry()
                if geom is None or geom.isEmpty():
                    continue
                pt = geom.asMultiPoint()[0] if geom.isMultipart() else geom.asPoint()
                if xform is not None:
                    pt = xform.transform(pt)

                row, col = src.index(pt.x(), pt.y())
                if 0 <= row < h and 0 <= col < w:
                    z_pred = float(band[row, col])
                    if z_pred != nodata and z_pred != -9999.0 and np.isfinite(z_pred):
                        fid_list.append(feat.id())
                        y_true_list.append(z_true)
                        y_pred_list.append(z_pred)

        return np.array(fid_list), np.array(y_true_list, dtype=float), np.array(y_pred_list, dtype=float)

    def _run_phase05_and_collect(self, scenario_id, combo_label, n_maps, agg_label, raster_path, scen_dir, test_layer, depth_field, context, feedback):
        """Run sdb_tools:sdb_05_reporting and return summary dict."""
        import numpy as np
        try:
            from Bathymetrix_AI.core.processing.reporting import calc_stats
        except (ImportError, ValueError):
            from core.processing.reporting import calc_stats
        p5_dir = os.path.join(scen_dir, "Phase_05_Scientific_Validation")
        os.makedirs(p5_dir, exist_ok=True)

        p5_params = {
            "INPUT_MAP_P3": raster_path,
            "INPUT_MAP_P4": raster_path,
            "INPUT_TRAIN": test_layer,
            "FIELD_TRAIN": depth_field,
            "INPUT_VALIDATION": test_layer,
            "FIELD_VAL_DEPTH": depth_field,
            "OUTPUT_FOLDER": p5_dir,
        }
        processing.run(
            "sdb_tools:sdb_05_reporting",
            p5_params,
            is_child_algorithm=True,
            context=context,
            feedback=feedback,
        )

        # Compute exact metrics directly from raster & test_layer
        _, y_true, y_pred = self._sample_raster_at_points(raster_path, test_layer, depth_field)
        if len(y_true) > 1:
            stats = calc_stats(y_true, y_pred)
        else:
            stats = {"R2": np.nan, "RMSE": np.nan, "MAE": np.nan, "Bias": np.nan, "wMAPE": np.nan}

        return {
            "Scenario_ID": scenario_id,
            "Temporal_Combination": combo_label,
            "No_of_Maps": n_maps,
            "Aggregation": agg_label,
            "N_Valid_Points": int(len(y_true)),
            "R2": round(float(stats["R2"]), 4) if np.isfinite(stats["R2"]) else np.nan,
            "RMSE_m": round(float(stats["RMSE"]), 4) if np.isfinite(stats["RMSE"]) else np.nan,
            "MAE_m": round(float(stats["MAE"]), 4) if np.isfinite(stats["MAE"]) else np.nan,
            "Bias_m": round(float(stats["Bias"]), 4) if np.isfinite(stats["Bias"]) else np.nan,
            "wMAPE_pct": round(float(stats["wMAPE"]), 2) if np.isfinite(stats["wMAPE"]) else np.nan,
            "Raster_Path": raster_path,
        }

    def processAlgorithm(self, parameters, context, feedback):
        try:
            from Bathymetrix_AI.infrastructure.dependency_manager import require_dependencies
        except (ImportError, ValueError):
            from infrastructure.dependency_manager import require_dependencies
        require_dependencies(
            ["numpy", "pandas", "rasterio", "scipy", "scikit-learn", "matplotlib"],
            algorithm_name=self.displayName(),
        )
        import numpy as np
        import pandas as pd
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        try:
            from Bathymetrix_AI.core.spectral.aggregation import spatiospectral_aggregate
            from Bathymetrix_AI.core.processing.reporting import calc_stats
            from Bathymetrix_AI.infrastructure.raster_io import write_qml_style
        except (ImportError, ValueError):
            from core.spectral.aggregation import spatiospectral_aggregate
            from core.processing.reporting import calc_stats
            from infrastructure.raster_io import write_qml_style

        start_time = time.time()
        sdb_folder = self.parameterAsString(parameters, self.INPUT_SDB_FOLDER, context)
        test_layer = self.parameterAsVectorLayer(parameters, self.INPUT_TEST, context)
        depth_field = self.parameterAsString(parameters, self.FIELD_TEST_DEPTH, context)
        out_folder = self.parameterAsString(parameters, self.OUTPUT_FOLDER, context)
        eval_common = self.parameterAsBool(parameters, self.EVALUATE_COMMON_POINTS, context)

        if not os.path.isdir(sdb_folder):
            raise QgsProcessingException(f"SDB folder not found: {sdb_folder}")
        if not test_layer or not test_layer.isValid():
            raise QgsProcessingException("Invalid Ground Truth Validation layer.")

        os.makedirs(out_folder, exist_ok=True)
        log_path = os.path.join(out_folder, "Scenario_Benchmark_Log.txt")

        t_map = self._discover_t_rasters(sdb_folder)
        sorted_keys = list(t_map.keys())
        n_periods = len(sorted_keys)
        feedback.pushInfo(f"Discovered {n_periods} period rasters: { {k: os.path.basename(v) for k, v in t_map.items()} }")

        summary_rows = []
        indiv_rows = []
        scenario_rasters = {}

        # ------------------------------------------------------------------
        # Step 1: Evaluate Individual Maps T1..Tn (S00_T1..S00_Tn) & pick S00
        # ------------------------------------------------------------------
        for idx, t_key in enumerate(sorted_keys, start=1):
            if feedback.isCanceled():
                raise QgsProcessingException("Cancelled by user.")
            feedback.setProgress(int(idx * 2))
            feedback.pushInfo(f"\n>>> Evaluating Individual SDB: S00_{t_key}...")

            t_dir = os.path.join(out_folder, f"S00_{t_key}")
            os.makedirs(t_dir, exist_ok=True)
            t_copy = os.path.join(t_dir, f"S00_{t_key}_SDB.tif")
            shutil.copy2(t_map[t_key], t_copy)
            t_clean = self._apply_cleanup(t_copy, t_copy, t_dir, f"S00_{t_key}", parameters, context, feedback)

            row = self._run_phase05_and_collect(
                f"S00_{t_key}", t_key, 1, "None", t_clean, t_dir, test_layer, depth_field, context, feedback
            )
            indiv_rows.append(row)
            scenario_rasters[f"S00_{t_key}"] = t_clean

        # Pick Best Individual SDB (lowest RMSE, tie-break highest R2)
        best_indiv = min(
            indiv_rows,
            key=lambda r: (r["RMSE_m"] if np.isfinite(r["RMSE_m"]) else 1e9, -(r["R2"] if np.isfinite(r["R2"]) else -1e9)),
        )
        s00_dir = os.path.join(out_folder, "S00")
        os.makedirs(s00_dir, exist_ok=True)
        s00_raster = os.path.join(s00_dir, f"S00_Best_Individual_{best_indiv['Temporal_Combination']}.tif")
        shutil.copy2(best_indiv["Raster_Path"], s00_raster)
        write_qml_style(s00_raster)
        s00_row = self._run_phase05_and_collect(
            "S00",
            f"Best Individual SDB ({best_indiv['Temporal_Combination']})",
            1,
            "None",
            s00_raster,
            s00_dir,
            test_layer,
            depth_field,
            context,
            feedback,
        )
        summary_rows.append(s00_row)
        scenario_rasters["S00"] = s00_raster
        feedback.pushInfo(
            f"★ S00 Best Individual SDB = {best_indiv['Scenario_ID']} (RMSE={s00_row['RMSE_m']} m, R2={s00_row['R2']})"
        )

        # ------------------------------------------------------------------
        # Step 2: Run S01 (Median) & S02 (Mean) on all N maps
        # ------------------------------------------------------------------
        all_paths = [t_map[k] for k in sorted_keys]

        s01_s02 = {}
        for sid, method in [("S01", "Median"), ("S02", "Mean")]:
            if feedback.isCanceled():
                raise QgsProcessingException("Cancelled by user.")
            feedback.pushInfo(f"\n>>> Running {sid}: {'+'.join(sorted_keys)} ({method})...")
            s_dir = os.path.join(out_folder, sid)
            os.makedirs(s_dir, exist_ok=True)
            raw_agg = os.path.join(s_dir, f"{sid}_Aggregated_{method}.tif")
            spatiospectral_aggregate(all_paths, raw_agg, method=method, feedback=feedback)
            clean_agg = self._apply_cleanup(raw_agg, raw_agg, s_dir, f"{sid}_{method}", parameters, context, feedback)

            row = self._run_phase05_and_collect(
                sid, "+".join(sorted_keys), n_periods, method, clean_agg, s_dir, test_layer, depth_field, context, feedback
            )
            summary_rows.append(row)
            scenario_rasters[sid] = clean_agg
            s01_s02[sid] = row

        # Determine best aggregation between S01 (Median) and S02 (Mean)
        s01_r = s01_s02["S01"]
        s02_r = s01_s02["S02"]
        if (s01_r["RMSE_m"], -s01_r["R2"]) <= (s02_r["RMSE_m"], -s02_r["R2"]):
            best_agg = "Median"
        else:
            best_agg = "Mean"

        feedback.pushInfo(
            f"\n★ Best Aggregation Selected: {best_agg} "
            f"(S01 Median RMSE={s01_r['RMSE_m']} m vs S02 Mean RMSE={s02_r['RMSE_m']} m)"
        )

        # ------------------------------------------------------------------
        # Step 3: Dynamically generate & run all k-combinations (k = N-1..2)
        # ------------------------------------------------------------------
        dynamic_specs = []
        sc_num = 3
        for k in range(n_periods - 1, 1, -1):
            for combo in itertools.combinations(sorted_keys, k):
                dynamic_specs.append((f"S{sc_num:02d}", list(combo)))
                sc_num += 1

        total_specs = len(dynamic_specs)
        for idx, (sid, t_keys) in enumerate(dynamic_specs, start=1):
            if feedback.isCanceled():
                raise QgsProcessingException("Cancelled by user.")
            feedback.setProgress(15 + int((idx / total_specs) * 80))
            combo_str = "+".join(t_keys)
            feedback.pushInfo(f"\n>>> Running {sid} ({combo_str}, {best_agg})...")

            s_dir = os.path.join(out_folder, sid)
            os.makedirs(s_dir, exist_ok=True)
            raw_agg = os.path.join(s_dir, f"{sid}_Aggregated_{best_agg}.tif")
            in_paths = [t_map[k] for k in t_keys]
            spatiospectral_aggregate(in_paths, raw_agg, method=best_agg, feedback=feedback)
            clean_agg = self._apply_cleanup(raw_agg, raw_agg, s_dir, f"{sid}_{best_agg}", parameters, context, feedback)

            row = self._run_phase05_and_collect(
                sid, combo_str, len(t_keys), best_agg, clean_agg, s_dir, test_layer, depth_field, context, feedback
            )
            summary_rows.append(row)
            scenario_rasters[sid] = clean_agg

        # ------------------------------------------------------------------
        # Step 4: Save Master Summary Tables
        # ------------------------------------------------------------------
        df_summary = pd.DataFrame(summary_rows + indiv_rows)
        summary_csv = os.path.join(out_folder, "Scenario_Comparison_Summary.csv")
        df_summary.to_csv(summary_csv, index=False, encoding="utf-8")

        common_csv = None
        df_common = None
        if eval_common:
            feedback.pushInfo("\n>>> Evaluating all scenarios on Common Valid Acoustic Points...")
            common_fids = None
            sampled_cache = {}
            all_items = summary_rows + indiv_rows
            for item in all_items:
                sid = item["Scenario_ID"]
                fids, yt, yp = self._sample_raster_at_points(item["Raster_Path"], test_layer, depth_field)
                sampled_cache[sid] = (fids, yt, yp)
                fid_set = set(fids.tolist())
                common_fids = fid_set if common_fids is None else (common_fids & fid_set)

            common_rows = []
            if common_fids and len(common_fids) > 1:
                for item in all_items:
                    sid = item["Scenario_ID"]
                    fids, yt, yp = sampled_cache[sid]
                    mask = np.isin(fids, list(common_fids))
                    st = calc_stats(yt[mask], yp[mask])
                    common_rows.append({
                        "Scenario_ID": sid,
                        "Temporal_Combination": item["Temporal_Combination"],
                        "No_of_Maps": item["No_of_Maps"],
                        "Aggregation": item["Aggregation"],
                        "N_Common_Points": int(np.sum(mask)),
                        "R2": round(float(st["R2"]), 4),
                        "RMSE_m": round(float(st["RMSE"]), 4),
                        "MAE_m": round(float(st["MAE"]), 4),
                        "Bias_m": round(float(st["Bias"]), 4),
                        "wMAPE_pct": round(float(st["wMAPE"]), 2),
                        "Raster_Path": item["Raster_Path"],
                    })
                df_common = pd.DataFrame(common_rows)
                common_csv = os.path.join(out_folder, "Common_Points_Summary.csv")
                df_common.to_csv(common_csv, index=False, encoding="utf-8")
                feedback.pushInfo(f"Saved Common Points Summary (N={len(common_fids)}): {common_csv}")

        # Generate RMSE Comparison Lollipop Chart (Fig_Scenario_RMSE_Comparison.png)
        fig_rmse_path = os.path.join(out_folder, "Fig_Scenario_RMSE_Comparison.png")
        try:
            df_fig = df_common if (df_common is not None and len(df_common) > 0) else df_summary
            df_fig = df_fig[~df_fig["Scenario_ID"].str.startswith("S00_")].sort_values("RMSE_m", ascending=False)
            if len(df_fig) > 0:
                fig_h = max(4.5, 0.35 * len(df_fig) + 1.5)
                fig, ax = plt.subplots(figsize=(9.5, fig_h))
                y_pos = np.arange(len(df_fig))
                rmses = df_fig["RMSE_m"].values.astype(float)
                labels = [f"{r['Scenario_ID']}  {r['Temporal_Combination']}" for _, r in df_fig.iterrows()]
                ax.hlines(y=y_pos, xmin=0, xmax=rmses, color="#95a5a6", linewidth=1.2)
                colors = [
                    "#1b9e77" if i == len(df_fig) - 1 else ("#d95f02" if r["Scenario_ID"] == "S00" else "#34495e")
                    for i, (_, r) in enumerate(df_fig.iterrows())
                ]
                ax.scatter(rmses, y_pos, color=colors, s=55, zorder=3)
                for yp, rv in zip(y_pos, rmses):
                    ax.text(rv + max(rmses) * 0.015, yp, f"{rv:.4f}", va="center", fontsize=8.5)
                ax.set_yticks(y_pos)
                ax.set_yticklabels(labels, fontsize=8.5)
                ax.set_xlabel("RMSE (m)", fontsize=10.5, fontweight="bold")
                ax.set_title(f"Temporal Aggregation Scenarios (N={n_periods} Periods, {len(df_fig)} Scenarios)", fontsize=11.5, fontweight="bold")
                ax.set_xlim(0, max(rmses) * 1.16)
                ax.grid(axis="x", linestyle=":", alpha=0.5)
                plt.tight_layout()
                plt.savefig(fig_rmse_path, dpi=300, bbox_inches="tight")
                plt.close(fig)
        except Exception:
            fig_rmse_path = None

        # Optional Excel export if openpyxl is available
        summary_xlsx = os.path.join(out_folder, "Scenario_Comparison_Summary.xlsx")
        try:
            with pd.ExcelWriter(summary_xlsx, engine="openpyxl") as writer:
                df_summary.to_excel(writer, sheet_name="All_Valid_Points", index=False)
                if df_common is not None:
                    df_common.to_excel(writer, sheet_name="Common_Points", index=False)
        except Exception:
            summary_xlsx = None

        elapsed = time.time() - start_time
        mins, secs = int(elapsed // 60), int(elapsed % 60)

        try:
            log_module_completion(
                module_title=f"Temporal Scenario Benchmark S00-S27 (Best Agg: {best_agg} - Elapsed: {mins}m {secs}s)",
                out_dir=out_folder,
                primary_files={
                    "Scenario Summary CSV": summary_csv,
                    "Common Points Summary CSV": common_csv,
                    "Scenario Summary Excel": summary_xlsx,
                },
                log_path=log_path,
                feedback=feedback,
            )
        except Exception:
            pass

        feedback.setProgress(100)
        return {
            "OUTPUT_FOLDER": out_folder,
            "SUMMARY_CSV": summary_csv,
            "COMMON_CSV": common_csv,
        }

    def createCustomParametersWidget(self, parent=None):
        try:
            from ..execution_dialog import create_controllable_dialog
        except (ImportError, ValueError):
            from qgis_interface.execution_dialog import create_controllable_dialog
        return create_controllable_dialog(self, parent)
