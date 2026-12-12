# 4.2 Coastal Dynamics & Sediment Transport

`sdb_tools:sdb_06_coastal_dynamics` · 4. Post-Processing & Dynamics

## Purpose and appropriate use

Compare multi-year bathymetry to quantify retained seabed elevation changes, volume summaries, shoreline changes and morphological stability.

## Data contract

Existing year-map master folder and output folder; optional target ROI polygon. Discovery accepts expected year folders and filenames such as Year_2023/SDB_2023.tif. Input maps must share reliable datum/sign and be well co-registered. Metre-based horizontal CRS and level units are necessary for m³ volumes. NoData, shallow-value and maximum-depth rules affect support.

Required/optional status below is the QGIS definition. Operational conditions in the interaction section take precedence when enabling a branch. Unknown scale, datum or CRS must be resolved from source metadata; the code cannot reconstruct missing provenance.

## Exact parameters

| Name | Interface description | Type | Default | Optional / advanced | Bounds or options / parent |
|---|---|---|---|---|---|
| INPUT_MASTER_FOLDER | 📂 [0] Master Output Folder (From Spatiotemporal Masterflow) | file | unset (None) | no | All files (*.*) |
| USER_OUTPUT_FOLDER | 📁 Output Results Folder | folderDestination | unset (None) | no | No explicit additional constraint exposed |
| SHORELINE_ROI | 🎯 [1.1] Study Area / Target ROI (Boundary & Calculation Polygon) | vector | unset (None) | yes | No explicit additional constraint exposed |
| TARGET_ROI_MODE | 🎯 [1.2] Target ROI Processing Mode | enum | 1 | no | 0: Clip Full Analysis to ROI (Crop Rasters & Vectors); 1: Calculate Sub-Region Quantities Only (Preserve Full Rasters) |
| COMPARISON_MODE | 📅 [2] Temporal Comparison Mode | enum | 0 | no | 0: Sequential (Year-to-Year); 1: Baseline Reference (First Year Fixed) |
| OVERALL_TREND_METHOD | 📈 [3] Overall Mass Balance Trend Method | enum | 0 | no | 0: Long-term Trend; 1: Net Difference |
| SHORELINE_DEPTH | ⚙️ [4] Shoreline Depth Threshold (m) [Default: 0.0] | number | 0.0 | no / advanced | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| GRID_RESOLUTION | ⚙️ [4] Grid Resolution for Mass Balance (m) [Default: 5.0] | number | 5.0 | no / advanced | min 0.1; max 1.7976931348623157e+308 |
| THRESHOLDING_MODE | 🧠 [AI] Detection Thresholding Mode (Otsu Auto / Manual) | enum | 0 | no / advanced | 0: Auto (Otsu's Method); 1: Manual |
| UNCERTAINTY_THRESHOLD | ⚙️ [Manual Override] Volumetric Base Threshold (m) [Default: 0.15] | number | 0.15 | no / advanced | min 0.0; max 1.7976931348623157e+308 |
| DEPTH_NOISE_FACTOR | 🛡️ [Physics] Depth-Dependent Noise Factor (e.g. 0.10 = 10%) | number | 0.1 | no / advanced | min 0.0; max 1.0 |
| MAX_ANALYZED_DEPTH | 🌊 [Physics] Depth of Closure (Max Analyzed Depth) in meters [Default: 25.0] | number | 25.0 | no / advanced | min 0.1; max 1.7976931348623157e+308 |
| UNCERTAINTY_MODE | 🎲 [Advanced] Temporal Uncertainty Mode | enum | 2 | no / advanced | 0: Classical Z-score (1.96σ); 1: Non-parametric (MAD); 2: Quantile Regression |
| QUANTILE_LEVEL | 🎲 [Advanced] Quantile Regression Confidence Level (0.50-0.99) | number | 0.95 | no / advanced | min 0.5; max 0.99 |
| MSI_INSTABILITY_THRESHOLD | ⚙️ [Manual Override] MSI Instability Threshold [0.5-1.0] | number | 0.75 | no / advanced | min 0.5; max 1.0 |

## Interactions and parameter selection

COMPARISON_MODE and OVERALL_TREND_METHOD define temporal membership; TARGET_ROI_MODE and SHORELINE_ROI define regional handling. THRESHOLDING_MODE chooses automatic/manual volume noise floor; DEPTH_NOISE_FACTOR adds a depth-dependent term. UNCERTAINTY_MODE chooses classical/MAD/quantile-related handling and QUANTILE_LEVEL affects quantile fits where suitable observations exist. MSI_INSTABILITY_THRESHOLD and maximum depth govern different operations; MSI is not the volume significance mask.


## Implemented processing

Discover/year-check depth/uncertainty maps → select sequential/baseline/overall comparisons → align grids → compute endpoint differences or OLS trend across years → estimate stability/noise surfaces → threshold retained changes and apply morphological opening → sum pixel-area volumes → generate shoreline, map and report products. Use actual implementation formulas in Methodology rather than outdated classical-LoD statements in source comments.

Equations and symbol definitions: [Methodology — Coastal change and hydrographic diagnostics](../Methodology.md). The normative branch is `processAlgorithm / TemporalAnalyticsEngine`; this manual does not infer accuracy from the method name.

## Outputs and interpretation

These are primary implemented filenames/templates, not a guarantee that every optional output exists. `<...>` denotes a source-derived substitution, not a literal directory name.

| Filename / template | Location | Contents and interpretation |
|---|---|---|
| Volumetric_Erosion_Accretion_<period>.tif | USER_OUTPUT_FOLDER / generated analysis folders | Retained signed elevation change in metres; positive accretion, negative erosion after sign inference; zero rejected/no retained change, -9999 outside support. |
| Morphological_Stability_Index_<period>.tif | Generated analysis folders | Dimensionless clipped [0,1] stability proxy. |
| Sediment_Mass_Balance.csv; Temporal_Analytics_Report.html | Generated output/report folders | Accretion/erosion/net volumes in m³ and comparison details. |
| Shoreline_Change_Polygons_<period>.shp; SDB_<YYYY>.tif | Generated output folders | Conditional shoreline change vector and copied input-year surfaces. |
| Coastal_Dynamics_Log.txt | USER_OUTPUT_FOLDER | Discovered files, settings, warnings and exact paths. |

### Declared QGIS output definitions

| Output key | Description | Type |
|---|---|---|
| USER_OUTPUT_FOLDER | 📁 Output Results Folder | outputFolder |
| OUTPUT_FOLDER | Coastal Dynamics Results Folder | outputFolder |

## Assumptions, limitations and common failures

Fewer than two discovered healthy years, wrong map selected by naming, empty shoreline contrast, misregistration mistaken for change, angular pixel area used as m² and incorrect inferred depth sign. Quantile/uncertainty operations may fall back; inspect warnings. Raster changes alone do not establish cause or sediment transport rate.


[Back to public tool inventory](../Tools.md)
