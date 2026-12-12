# Studio outputs, Materials and cache — v9.0

This page describes the **Studio project workspace**, not the Toolbox output folder. A project contains source observations, period-level products, aggregated maps, correction outputs and scientific reports. Not every product exists in every project. The actual project state, accepted inputs and enabled operations determine which files are written.

## 1. Project layout

```text
<Project folder>/
  00_Materials/
    Imagery/Source_Scenes/
    ICESat-2/ or InSitu/
  Phase_01_Preprocessing/
    Water_Clarity/
    Monthly_Composites/
    Water_Mask/ and OSW/
    Scene_XX_YYYY-MM/
  Phase_02_Filtering/Scene_XX_YYYY-MM/
  Phase_03_Initial_Modeling/
    Scene_XX_YYYY-MM/
    Aggregated_Results/
      Aggregated_Depth_Median.tif
      Aggregated_OSW_Boundary_Polygon.gpkg
  Phase_04_Adaptive_Refinement/
  Phase_05_Scientific_Validation/
    Figures/ Tables/ Reports/
  99_Cache/
  project.json
  project_layout.json
  Outputs_Index.csv
  Folder_Guide.html
```

This phase-first layout applies to new projects. See [Project folder layout](Output_Layout.md). Existing unmarked projects keep their original directories and are not moved. Earlier projects may retain source data in legacy locations. The plugin reads those locations where supported. Changing storage preferences does not move an existing project. Keep the entire project together when making a backup.

## 2. Source and preparation data — preserve these files

| Product | What it contains | Why it matters |
|---|---|---|
| `project.json` | Project selections, accepted inputs and result references | Reopening the project and tracking its scientific configuration. |
| `Phase_01_Preprocessing/Water_Clarity` | NOAA Kd490 source information and monthly analysis | Explains why periods were selected. Lower Kd490 generally means lower light attenuation, not guaranteed seabed visibility. |
| `00_Materials/Imagery/Source_Scenes` | Downloaded source assets and metadata | Records sensor, acquisition date, bands and provenance. |
| `Phase_01_Preprocessing/Monthly_Composites` | Reviewed RGB and spectral composites | RGB is for visual review; the spectral assets supply model inputs. |
| `ICESat-2` | ATL24 source and accepted point records | Reference observations and source quality information. |
| `InSitu` | Imported survey snapshots and provenance | Preserves local reference data and import decisions. |

## 3. Per-period processing products

| Location / file | Meaning and use |
|---|---|
| `Phase_01_Preprocessing/Study_Area.gpkg` | Spatial boundary used in processing. Compare it with the approved study area. |
| `Phase_01_Preprocessing/07_OSW_Boundary_Polygon.gpkg` | Approved optical shallow-water extent, where saved. Check its geometry against the imagery. |
| `Phase_01_Preprocessing/03_Feature_Stack.tif` | Aligned numerical predictors used for sampling and prediction. Band order and the feature recipe matter. Do not substitute an RGB image. |
| `Phase_02_Filtering/point_quality_XX.csv` | Reference-point audit for the period. Review retained/excluded points and available reasons before trusting the model. |
| `Phase_03_Initial_Modeling/3_All_Algorithms_Benchmark.csv` | Candidate model metrics and ranking. These are development/selection results, not a substitute for independent survey accuracy. |
| `Phase_03_Initial_Modeling/3_Feature_Selection.csv` | Feature-selection information. Review which predictors are retained and the associated selection measures. |
| `3_Initial_Global_Depth_Raw.tif` | Uncleaned prediction, when generated. Use as a comparison baseline for post-processing. |
| `3_Initial_Global_Depth_Cleaned.tif` | Period prediction after enabled cleaning. Inspect removed cells and compare with the raw map. |
| Model files, diagnostics and provenance | Trained models, feature recipes, trial/score records and plots where available. Retain for reproducibility; do not load untrusted serialized models. |

## 4. Aggregation and spatial correction

- `Aggregated_Depth_Median.tif`: pixel-wise Median of the successfully produced accepted period maps using valid predictions (one map is copied directly). Studio labels the Stage 3 aggregate as signed orthometric seabed elevation in metres relative to EGM2008. This is the intended reference for unshifted ATL24 `ortho_h` training. For imported local points, inspect the input datum and conversion provenance: the Studio MSL pathway does not compute a geoid shift between MSL and EGM2008, even where the Stage 3 raster tag says EGM2008. Do not treat that tag as proof of a completed vertical transformation. It is not a temporal subset-selection result and does not guarantee lower RMSE than every individual map.
- `Aggregated_OSW_Boundary_Polygon.gpkg`: copy of the accepted OSW polygon when enabled and available. The current Studio fusion writer does not create `Aggregated_Intersection_Mask.tif`; that name belongs to Toolbox aggregation and may occur in legacy/reset references. Inspect the actual valid raster support before comparing areas or volumes.
- `status.json`, `run_provenance.json`, `operations.jsonl`: run records where present. They help identify the inputs, configuration, completed work and execution status.
- `Phase_04_Adaptive_Refinement/`: optional accepted correction products. Baseline-stem-based `*_Corrected_*.tif` is the corrected map; `*_TotalCorrection_m.tif` is the total additive correction, not a depth map. `*_MeanShiftOnly.tif`, `*_MeanShiftOffset_m.tif` and `*_SpatialResidual_m.tif` are created for applicable correction modes. Review `ControlPoint_Residuals.csv` to understand the reference differences and correction support. The final map may also be available as `Phase04_Final_Depth_OSW_Clipped.tif`.


**Studio correction reference:** Stage 4 correction rasters copy baseline tags and can update `vertical_reference` using the control datum conversion record. EGM2008 controls retain the same reference; tidal controls may be converted to MSL using GOT4.10c, or MSL may be accepted as declared, with no geoid transformation to EGM2008. Check `correction_reference`, `vertical_reference`, `datum_approximation` and the control provenance. Correction grids represent additive differences in metres, not absolute elevations. Do not assume the corrected map has a rigorously transformed EGM2008 reference when an MSL approximation is used.

The correction products use metres. A positive correction is additive to the stored elevation; it is not necessarily positive water depth. The correction grid is derived from controls; it is not independent validation. Use separate validation measurements to determine whether correction improves the result.

## 5. Validation and exports

`Aggregated_Results/Phase_05_Scientific_Validation` stores applicable validation outputs and report products. `Bathymetrix_AI_Report.pdf` summarizes the selected results and recorded processing information. Depending on export options, an organized export may include:

| Export product | Interpretation |
|---|---|
| `Monthly_Kd490.csv`, `Contributing_Cells.csv` | Monthly rankings, coverage and contributing source cells. |
| `Band_Map.csv`, `Composite_Info.csv`, `Source_Scenes.csv` | Band mapping, accepted period metadata and source lineage. |
| `ATL24_Reviewed.csv` or `InSitu_Reviewed.csv`, `Review_Status.csv` | Accepted reference review records, not independent validation unless reserved for that role. |
| `SDB_Raw.tif`, `SDB_Filtered.tif`, `Global_SDB.tif`, `Corrected_SDB.tif` | Exported period predictions, aggregate result and optional corrected result. |
| `All_Algorithms_Benchmark.csv`, `Feature_Selection.csv` | Model metrics, score and feature diagnostics. |
| `Control_Point_Review.csv` | Control acceptance, datum and residual information, where available. |
| `Accuracy_Metrics.csv` | Map-specific N, R², RMSE, MAE, Bias and wMAPE for available reference comparisons. |
| `Process_Timing.csv` | Recorded execution times and statuses; earlier unrecorded work may be unknown. |
| `Export_Checksums.csv` | Export integrity records where generated. |

Read the sample count and reference source for each accuracy result. A missing metric or absent optional file is not a zero error. For a fair comparison use the same valid independent soundings, vertical datum and depth convention. A report is not a certified hydrographic survey.

## 6. Cache and Pause/Resume

Open **Actions > Outputs and cache guide** to refresh `Outputs_Index.csv`, `cache/Cache_Index.csv` and `Folder_Guide.html`. The indexes show paths, purpose, existence, file counts and size when calculated.

| Cache area | Can it be recreated? |
|---|---|
| `99_Cache/scene_rgb` and `99_Cache/quality-views` | Preview and review products can normally be regenerated. |
| `99_Cache/stage3-checkpoints` | Completed computation checkpoints; deleting them may lose Resume progress. |
| `99_Cache/Previous_Results` | Previous output backups with restore records; preserve them if earlier results matter. |
| Shared preview cache | Rebuildable display assets, but shared by projects when configured. |

Do not delete the entire cache to fix a running or paused process. Wait for the confirmed Paused state and preserve the saved project and checkpoint files before closing QGIS. See [Studio guide](Studio_Guide.md) for execution control and [Validation and limitations](Validation_and_Limitations.md) for scientific interpretation.

## 7. Which map should I open first?

For a completed Studio project, load the accepted corrected map if correction was applied, or the aggregate Median map otherwise. Keep the raw/cleaned period maps, aggregate map, masks and independent validation report available for comparison. A raster may contain NoData outside the supported area; NoData is not zero depth. Check CRS, units, vertical datum and depth/elevation sign before exporting or calculating volumes.

For Toolbox output filenames and parameters, the distribution also includes `Outputs_Description.md` at the plugin root. The two interfaces share scientific concepts but not necessarily identical filenames or settings.

## 8. Toolbox output guide — quick reference

The Toolbox uses its own output directory. Typical products include:

| Phase or tool | Main products to inspect |
|---|---|
| Phase 01 | `01_Land_Water_Mask.tif`, `02_Sunglint_Corrected.tif` (when enabled), `03_Feature_Stack.tif`, OSW threshold statistics, `06_Final_OSW_Mask.tif`, `07_OSW_Boundary_Polygon.gpkg`. |
| Phase 02 | `2_Cleaned_Training_Data.shp`, `2_Outliers_Rejected.shp` and filtering diagnostic figures. |
| Phase 03 | Actual model input points, feature analysis, `3_All_Algorithms_Benchmark.csv`, initial and cleaned predictions. |
| Phase 04 | Residual-error raster, refinement model diagnostics and refined depth surface. |
| Phase 05 | `SDB_Validation_Dashboard.html`, `5_FINAL_SUMMARY.txt`, `5_Validation_Raw_Data.csv`, depth-stratified errors and validation plots. |
| Post-SpatioSpectral benchmark | Scenario folders, aggregated rasters, `Scenario_Comparison_Summary.csv`, optional spreadsheet, common-point summary when enabled and RMSE comparison figure. |
| Coastal Dynamics | `Temporal_Analytics_Report.html`, `Coastal_Dynamics_Log.txt`, `Morphological_Stability_Index_[First]_[Last].tif` (dimensionless), `Volumetric_Erosion_Accretion_[First]_[Last].tif` (vertical change in m, not m³), `Sediment_Mass_Balance.csv` (volume in m³). |

The standalone `Outputs_Description.md` in the plugin root contains the extended Toolbox manual and parameter descriptions. The above products are examples, not a promise that every option generates every file.

### Safe checkpoint migration

New generic Studio checkpoints are `.bcp.zip` data archives containing JSON and numeric NumPy arrays. Old pickle checkpoints are ignored and fitted estimators are recomputed after restart; do not convert untrusted pickle files. Completed data artifacts and cooperative same-session Pause/Resume/Cancel remain available. See [Security and migration](Security_and_Migration.md).
