# 3.1 Phase 01: Pre-processing & Indices

`sdb_tools:sdb_phase1_preprocessing` · 3. Step-by-Step Modular Pipeline

## Purpose and appropriate use

Prepare a multispectral image for bathymetric modelling. Use this phase first to inspect predictors and candidate water/OSW support before a long model search.

## Data contract

Required: a georeferenced multispectral raster and output folder. Optional water/deep-water polygons are conditional on the selected method. Input values must have a known scale/offset and band ordering. Output grids inherit the image CRS; use projected metre units for subsequent slope/distance operations. Features are dimensionless; masks are binary, not depths.

Required/optional status below is the QGIS definition. Operational conditions in the interaction section take precedence when enabling a branch. Unknown scale, datum or CRS must be resolved from source metadata; the code cannot reconstruct missing provenance.

## Exact parameters

| Name | Interface description | Type | Default | Optional / advanced | Bounds or options / parent |
|---|---|---|---|---|---|
| INPUT_RASTER | Input Satellite Image (Raw) | raster | unset (None) | no | No explicit additional constraint exposed |
| OUTPUT_FOLDER | Output Folder (For Module 1 Results) | folderDestination | unset (None) | no | No explicit additional constraint exposed |
| COASTAL_BAND | Coastal/Aerosol Band [Optional] | band | 1 | yes | parent INPUT_RASTER |
| BLUE_BAND | Blue Band | band | 2 | no | parent INPUT_RASTER |
| GREEN_BAND | Green Band | band | 3 | no | parent INPUT_RASTER |
| RED_BAND | Red Band | band | 4 | no | parent INPUT_RASTER |
| NIR_BAND | NIR Band [Optional] | band | 8 | yes | parent INPUT_RASTER |
| SWIR_BAND | SWIR Band (For 3 Indices Mask) [Optional] | band | 11 | yes | parent INPUT_RASTER |
| ENABLE_MASKING | 1A. Enable Auto/Manual Masking | boolean | true | no | No explicit additional constraint exposed |
| MASKING_METHOD | 1B. Water Masking Method | enum | 0 | no | 0: Otsu (Automatic NDWI); 1: Manual NDWI Threshold; 2: 3 Indices Equation (NDWI, MNDWI, NWI); 3: Smart Hybrid (Dynamic Auto) |
| INPUT_WATER_POLY | 1C. Input Water Polygon [optional] | vector | unset (None) | yes | No explicit additional constraint exposed |
| MANUAL_THRESHOLD | Manual Threshold | number | 0.0 | yes | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| OTSU_ADJUSTMENT | Otsu Threshold Adjustment | number | 0.0 | no | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| MASK_KERNEL_SIZE | Mask Cleanup Kernel Size (Smoothness) | number | 3 | no | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| APPLY_SUNGLINT | 2. Apply Sunglint Correction (Hedley) | boolean | true | no | No explicit additional constraint exposed |
| SUNGLINT_PERCENTILE | Sunglint NIR Minimum Percentile | number | 1.0 | no | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| FEATURE_SELECTION | 3. Output Feature Stack Selection | enum | [1, 2, 3, 4, 5, 6, 7, 8] | yes | 0: [All Raw Bands] All Bands from Input Image (Raw Reflectance / DN); 1: [All Log Bands] All Bands from Input Image (Log-Transformed); 2: [Ratio] Log(Blue) / Log(Green); 3: [Ratio] Log(Blue) / Log(Red); 4: [Ratio] Log(Coastal) / Log(Green); 5: [Ratio] Log(Green) / Log(NIR); 6: [Ratio] Log(Red) / Log(NIR); 7: [Index] NDWI (Green - NIR) / (Green + NIR); 8: [Custom] Band Math Calculator; multiple selections |
| BAND_MATH_FORMULA | Custom Band Math Formula (e.g. (B2-B3)/(B2+B3) or Log_B2/Log_B3) | string |  | yes | No explicit additional constraint exposed |
| APPLY_DEEPWATER | 4. Apply Deep Water Filter | boolean | true | no | No explicit additional constraint exposed |
| DEEPWATER_METHOD | Deep Water Definition Method | enum | 2 | no | 0: Automated Knee-Point Extinction; 1: Turbidity-Invariant Log-Ratio Extinction; 2: Multi-Otsu / GMM Spectral Clustering [Recommended]; 3: Automatic (NIR Percentile Fallback); 4: Manual Polygon ROI; 5: Shallow Water Bound (OSW Polygon) |
| DEEPWATER_ROI | Deep Water ROI (Polygon) [Optional if Manual Mode] | vector | unset (None) | yes | No explicit additional constraint exposed |
| NIR_PERCENTILE_OSW | NIR Percentile for Deep Water (e.g. 10%) | number | 10.0 | no | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| APPLY_TURBIDITY | Apply Turbidity Filter | boolean | false | no | No explicit additional constraint exposed |
| TURBIDITY_THRESHOLD | Turbidity Threshold (e.g. 0.02 or 200) | number | 200 | no | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| OSW_MEDIAN_SIZE | OSW Mask Median Filter Size (0 to disable) | number | 5 | no | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| FILL_INTERNAL_HOLES | Fill All Internal Holes in OSW Mask | boolean | true | no | No explicit additional constraint exposed |
| EXTRACT_POLYGON | Extract OSW Mask as Polygon | boolean | true | no | No explicit additional constraint exposed |
| NUM_THREADS | Processing Threads | number | 4 | no | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |

## Interactions and parameter selection

ENABLE_MASKING gates MASKING_METHOD and its manual/Otsu/polygon controls. APPLY_SUNGLINT gates SUNGLINT_PERCENTILE. APPLY_DEEPWATER gates DEEPWATER_METHOD, DEEPWATER_ROI and relevant OSW controls. FEATURE_SELECTION must include the custom index and BAND_MATH_FORMULA must be nonempty to add custom band math. Band indices are one-based. Invalid mappings can be clamped/fallback-mapped by generate_features; explicitly verify band descriptions instead of relying on this fallback.


## Implemented processing

Read band mappings and method controls → create a land/water mask if enabled → optionally correct sunglint → build selected raw/log/index/custom features → optionally identify the OSW domain and polygon → combine eligible prediction masks. See Methodology for reflectance/log-ratio, NDWI and glint equations. OSW branches have different threshold/statistics rules; inspect the chosen branch and mask rather than interpreting a label as a measured extinction depth.

Equations and symbol definitions: [Methodology — Reflectance features and masks](../Methodology.md). The normative branch is `run_phase01_preprocessing`; this manual does not infer accuracy from the method name.

## Outputs and interpretation

These are primary implemented filenames/templates, not a guarantee that every optional output exists. `<...>` denotes a source-derived substitution, not a literal directory name.

| Filename / template | Location | Contents and interpretation |
|---|---|---|
| 03_Feature_Stack.tif | OUTPUT_FOLDER | Selected predictors; Float32 stack with band descriptions and -9999 invalid cells. |
| 01_Land_Water_Mask.tif | OUTPUT_FOLDER | Conditional water mask; 1 selected water, 0 excluded. |
| 02_Sunglint_Corrected.tif | OUTPUT_FOLDER | Conditional corrected imagery; does not imply independent bathymetric validity. |
| 4_OSW_Filtered_Stack.tif | OUTPUT_FOLDER | Conditional OSW-filtered predictor stack. |
| 05_ShallowWater_Pixel_Mask.tif; 06_Final_OSW_Mask.tif; 07_OSW_Boundary_Polygon.gpkg | OUTPUT_FOLDER | Conditional raw/clean optical domain and vector boundary. |
| 08_Combined_Prediction_Mask.tif | OUTPUT_FOLDER | Conditional joint prediction support. |
| 01_Preprocessing_Log.txt | OUTPUT_FOLDER | Settings, warnings and located products. |

### Declared QGIS output definitions

| Output key | Description | Type |
|---|---|---|
| OUTPUT_FOLDER | Output Folder (For Module 1 Results) | outputFolder |
| OUTPUT_FEATURES | Output Feature Stack | outputRaster |
| OUTPUT_MASK | Output Water Mask | outputRaster |
| OUTPUT_OSW_POLY | Output OSW Polygon | outputVector |

## Assumptions, limitations and common failures

Wrong band order, scaled DN treated as physical reflectance, empty/incorrect polygons, insufficient histogram separation, excessive masking and invalid custom formulas. Some optional failures are warnings; check valid coverage and returned paths.


[Back to public tool inventory](../Tools.md)
