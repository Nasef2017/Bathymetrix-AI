# 3.2 Phase 02: In-Situ Filtering & RANSAC

`sdb_tools:sdb_02_filtering` · 3. Step-by-Step Modular Pipeline

## Purpose and appropriate use

Screen reference points against an optical log-ratio trend. Use to inspect observations inconsistent with the selected optical relationship; rejection does not prove a survey point is wrong.

## Data contract

Required feature raster, point vector, numeric depth field and output folder. Eligible points must overlap valid positive numerator/denominator bands. Coordinates are reprojected/sampled with fallback handling; confirm CRS. Target units follow the field (normally signed metres). Missing/empty/zero depth values are rejected; at least 20 eligible candidates are required. Other nonfinite handling should not be assumed equivalent to Phase 03.

Required/optional status below is the QGIS definition. Operational conditions in the interaction section take precedence when enabling a branch. Unknown scale, datum or CRS must be resolved from source metadata; the code cannot reconstruct missing provenance.

## Exact parameters

| Name | Interface description | Type | Default | Optional / advanced | Bounds or options / parent |
|---|---|---|---|---|---|
| INPUT_STACK | Input Feature Stack (Phase 01) | raster | unset (None) | no | No explicit additional constraint exposed |
| INPUT_POINTS | Raw ICESat-2 Points | vector | unset (None) | no | No explicit additional constraint exposed |
| FIELD_DEPTH | Depth Field | field | ortho_h | no | parent INPUT_POINTS |
| FILTER_MODE | Filtering Strategy | enum | 2 | no | 0: Linear RANSAC; 1: LS Variance Fit; 2: Huber Variance Fit |
| BLUE_BAND | Numerator Band (e.g., Blue) | band | 2 | no | parent INPUT_STACK |
| GREEN_BAND | Denominator Band (e.g., Green) | band | 3 | no | parent INPUT_STACK |
| RESIDUAL_THRESHOLD | Threshold/Multiplier (0=Auto) | number | 0.0 | no | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| RANSAC_MAX_TRIALS | RANSAC Max Trials | number | 100 | no | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| OUTPUT_FOLDER | Output Folder | folderDestination | unset (None) | no | No explicit additional constraint exposed |

## Interactions and parameter selection

FILTER_MODE changes RESIDUAL_THRESHOLD units: mode 0 uses metres, modes 1/2 use a sigma multiplier; zero selects automatic behaviour. RANSAC_MAX_TRIALS also supplies max_iter to Huber. BLUE_BAND/GREEN_BAND refer to the supplied stack, not necessarily original sensor band numbers.


## Implemented processing

Resolve depth field and coordinate alignment → sample bands → compute robust-scale log ratio → enforce ratio bounds → fit Linear RANSAC, LS Variance Fit or Huber Variance Fit → export accepted/rejected points and estimated sigma proxies → draw trend/variance/envelope diagnostics. Exact screening equations are in Methodology.

Equations and symbol definitions: [Methodology — Toolbox Phase 02 point screening](../Methodology.md). The normative branch is `run_phase02_filtering`; this manual does not infer accuracy from the method name.

## Outputs and interpretation

These are primary implemented filenames/templates, not a guarantee that every optional output exists. `<...>` denotes a source-derived substitution, not a literal directory name.

| Filename / template | Location | Contents and interpretation |
|---|---|---|
| 2_Cleaned_Training_Data.shp | OUTPUT_FOLDER | Retained point observations, with SDB_Uncert sigma proxy in target units; OUTPUT_CLEAN_VEC points here. |
| 2_Outliers_Rejected.shp | OUTPUT_FOLDER | Rejected candidate points with the same proxy; source rows ineligible before trend fitting are not all represented here. |
| 2_Plot_1_Trend.png; 2_Plot_2_Variance.png; 2_Plot_3_Envelope.png | OUTPUT_FOLDER | Screening diagnostics; not independent accuracy plots. |
| 02_Filtering_Log.txt | OUTPUT_FOLDER | Candidate/retained/rejected counts and runtime paths. |

### Declared QGIS output definitions

| Output key | Description | Type |
|---|---|---|
| OUTPUT_FOLDER | Output Folder | outputFolder |
| OUTPUT_CLEAN_VEC | Output Clean Vector Points | outputVector |

## Assumptions, limitations and common failures

Fewer than 20 eligible points, near-constant or badly scaled bands, no overlap, incorrect target sign/datum and an envelope that removes scientifically important bottom types. Inspect both rejected counts and the input eligibility counts.


[Back to public tool inventory](../Tools.md)
