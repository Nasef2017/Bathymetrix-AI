# Outputs and interpretation

Exact products depend on the selected tool, enabled branches and successful processing. Use the returned output paths, Process Log and project output index to locate the accepted products. The [tool pages](Tools.md) list primary filenames and conditional generation rules. A feature sink uses the destination selected by the user; it does not have a fixed filename.

## Studio project structure

New projects use this phase-first structure. Scene names are generated from the accepted periods; they are not fixed sample identifiers.

```text
<project>/
  00_Materials/
    Study_Area/
    Imagery/
    ICESat-2/
    InSitu/
    Control_Points/
  Phase_01_Preprocessing/
    Water_Clarity/
    Monthly_Composites/
    Imported_Composites/
    Water_Mask/
    OSW/
    <scene>/
  Phase_02_Filtering/<scene>/
  Phase_03_Initial_Modeling/
    <scene>/
    Aggregated_Results/
  Phase_04_Adaptive_Refinement/
  Phase_05_Scientific_Validation/
    Figures/
    Tables/
    Reports/
    Profiles/
  99_Cache/
  project.json
  project_layout.json
  process.log
  Folder_Guide.html
  Outputs_Index.csv
```

`project_layout.json` identifies the supported layout. Unmarked existing projects retain the legacy Materials/derived/cache/Scene-first arrangement. Do not move products manually and assume saved references will update automatically. The Toolbox retains its own output-folder conventions; in particular its SpatioSpectral runner uses scene-first phase folders. The organized Studio layout is not a blanket remapping of every Toolbox output.

## Main scientific products

| Product | Contents | Interpretation |
|---|---|---|
| `03_Feature_Stack.tif` | Selected predictor bands and band descriptions | Model input; not bathymetry. Check recipe, ordering, scale and valid coverage. |
| `01_Land_Water_Mask.tif` | Selected water cells | Spatial eligibility, not an accuracy certificate. |
| `05_ShallowWater_Pixel_Mask.tif`, `06_Final_OSW_Mask.tif` | Raw/final optical domain | Compare to the source image and accepted OSW polygon. |
| `2_Cleaned_Training_Data.shp`, `2_Outliers_Rejected.shp` | Retained/rejected fitted-screen candidates | Inspect together with input eligibility counts and sigma proxies. |
| `3_Actual_Model_Input_Points.shp` | Usable model-input points/features | Covers inputs before split; it is not the independent validation set. |
| `3_All_Algorithms_Benchmark.csv` | Candidate metrics and rankings | Internal model comparison under the selected controls. |
| `3_Initial_Global_Depth_Raw.tif` | Pre-cleaning prediction | Compare with the filtered map to understand cleaning effects. |
| `3_Initial_Global_Depth_Median.tif` | Studio median-filtered monthly prediction | Spatial filtering, distinct from multi-period fusion. |
| `3_Initial_Global_Depth_Cleaned.tif` and conditional SlopeFiltered/NoPositives variants | Enabled cleanup products | The final selected path depends on the tool; inspect status/return value. |
| `Aggregated_Depth_Median.tif` | Studio Combined Median of accepted final period maps | Consolidated signed-elevation prediction. |
| `Aggregated_Depth_<method_tag>.tif` | Toolbox fusion result | Method and any subsequent cleanup suffix are source-generated. The returned path is authoritative. |
| `4-Residual_Error_Map.tif` | Estimated residual/correction field | Additive correction component; not a complete depth map. |
| `Phase4_Adaptive_Depth.tif`, `4-Refined_Model.tif` | Phase 04 correction/retraining products | Different implementation branches can use different filenames. |
| `3_Initial_Global_Uncertainty.tif`, `4-Refined_Uncertainty.tif` | Empirical uncertainty proxies | Interpret using the implemented estimator and independent uncertainty assessment. |
| `5_Validation_Raw_Data.csv` | Observed/predicted pairs and set labels | Inspect actual evaluation support and whether a training fallback occurred. |
| `5_Stratified_Error_Analysis.csv` | Counts and depth-band metrics | Compare only compatible units, datum and reference populations. |
| `5_FINAL_SUMMARY.txt` | Summary of initial/refined assessment | Read with the raw pairs and plots. |

Studio correction products include a source-derived stamp and mode: `<stamp>_Corrected_<mode>.tif`, `<stamp>_TotalCorrection_m.tif`, conditional `<stamp>_MeanShiftOnly.tif`, `<stamp>_MeanShiftOffset_m.tif` and `<stamp>_SpatialResidual_m.tif`. `ControlPoint_Residuals.csv` records paired controls, and `status.json` identifies the baseline, settings and artifacts. A standardized `Phase04_Final_Depth_OSW_Clipped.tif` copy may also be created by the applicable path.

## Raster values, units and NoData

Toolbox model maps inherit the target field's level units/reference; a field name alone does not establish EGM2008. Studio targets signed underwater elevation in metres and records its vertical-reference convention in tags. Check imported-point and correction provenance when comparing MSL/geoid/chart-datum data.

Numeric NoData commonly uses `-9999`; some Studio prepared stacks use NaN. The actual raster profile and mask are authoritative. NoData is not zero depth. Positive-elevation removal is a separate operation and can remove valid positive-down depths if the sign convention is wrong. `0` in a mask means excluded; `0` in a retained-change raster can mean no change above the configured threshold.

Raster CRS, transform, resolution, dimensions and band descriptions are part of the data contract. Masks and depth rasters should be co-registered when required. Resampling affects support and values but does not increase measured spatial detail.

## Datum and error tools

Alignment exports `ATL24_Aligned.shp` with `orig_z`/`aligned_z`, matched-pair depth-band tables, `MBES_Mesh.tif`, a selected-track line and profile image. The applied shift is empirical mean reference-minus-ATL24, not automatically a general geodetic datum model.

The Tidal Datum Converter writes the selected output sink with `Shift_Applied_m` and `Final_Level` (metres). Its amplitude-based formulas and coastal/unit handling are specified in [Methodology](Methodology.md).

Spatial Error Maps write `Spatial_Signed_Error_Before.tif` / `Spatial_Abs_Error_Before.tif` and optional After variants. Signed error is SDB minus interpolated reference mesh. Point Shapefile residuals instead use each actual sounding's level. Keep these two support populations distinct. QML files control styling and do not change numerical errors.

## Coastal change products

`Volumetric_Erosion_Accretion_<period>.tif` stores **vertical change in metres**, with positive accretion and negative erosion after the implemented sign handling. It is not cubic metres per cell. `Sediment_Mass_Balance.csv` reports summed accretion, erosion and net balance in **m³**, using pixel area. `Morphological_Stability_Index_<period>.tif` is a clipped dimensionless stability proxy. Review the actual comparison period, support and noise/depth controls.

`SDB_<YYYY>.tif` in a dynamics report output can be a copied source yearly map. Shoreline-change polygons and classification statistics are conditional analysis products; their presence does not establish measured sediment cause or field-confirmed habitat.

## Reports, models and retained project files

Masterflow report products can include `SDB_Validation_Dashboard.html`, `SDB_Executive_Summary_Dashboard.html` and `SDB Technical Report.html`. Keep associated images/tables with the report. Standalone Phase 05 does not necessarily create every masterflow dashboard. New Studio Phase 05 routes figures, tables and reports into their corresponding subfolders.

Exported `.pkl` model files retain fitted-model artifacts, but the hardened application does not load project/checkpoint pickles. Keep them as provenance and do not load files from untrusted sources. Resume uses safe data checkpoints and may recompute unsupported fitted objects. Preserve source snapshots, settings, provenance and logs; remove cache only when its dependent jobs are inactive and the data can be regenerated.
