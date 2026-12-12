# 2.3 ICESat-2 Vertical Datum Alignment (EGM2008 -> Local Datum)

`sdb_tools:sdb_icesat2_datum_alignment` · 2. Data Acquisition & Datum

## Purpose and appropriate use

Estimate one empirical vertical shift from spatially matched ATL24 and local reference soundings, and inspect before/after discrepancies.

## Data contract

Two point vectors, their numeric level fields, output folder; optional track identifier. Levels must be in metres with compatible sign. Matching uses a metric CRS derived by _get_metric_crs; inspect that CRS if input projection units are unusual. Missing/nonfinite/-9999 levels are excluded; at least five valid points in each source are required.

Required/optional status below is the QGIS definition. Operational conditions in the interaction section take precedence when enabling a branch. Unknown scale, datum or CRS must be resolved from source metadata; the code cannot reconstruct missing provenance.

## Exact parameters

| Name | Interface description | Type | Default | Optional / advanced | Bounds or options / parent |
|---|---|---|---|---|---|
| INPUT_MBES_PTS | 🔵 [1] MBES Reference Points (Local Datum — e.g. LAT / CD / MSL) | vector | unset (None) | no | No explicit additional constraint exposed |
| FIELD_MBES_DEPTH | 📏 [2] MBES Depth/Elevation Field | field | Final_Leve | no | parent INPUT_MBES_PTS |
| INPUT_ATL24_PTS | 🛰️ [3] ICESat-2 ATL24 Points (ortho_h rel. to EGM2008) | vector | unset (None) | no | No explicit additional constraint exposed |
| FIELD_ATL24_DEPTH | 📏 [4] ATL24 Elevation Field (ortho_h / EGM2008) | field | ortho_h | no | parent INPUT_ATL24_PTS |
| FIELD_TRACK_ID | 🛤️ [5] ATL24 Track/RGT Field [Optional] | field | unset (None) | yes | parent INPUT_ATL24_PTS |
| MAX_MATCH_DIST_M | 📐 [6] Max Spatial Matching Distance (m) | number | 10.0 | no | min 1.0; max 200.0 |
| BIN_WIDTH_M | 📊 [7] Depth Bin Width (m) | number | 5.0 | no | min 1.0; max 50.0 |
| GRID_RES_M | 🗺️ [8] MBES Mesh Resolution (m) | number | 10.0 | no | min 1.0; max 100.0 |
| OUTPUT_FOLDER | 📁 [9] Output Folder | folderDestination | unset (None) | no | No explicit additional constraint exposed |

## Interactions and parameter selection

MAX_MATCH_DIST_M controls correspondence and therefore the offset; BIN_WIDTH_M changes assessment bins; GRID_RES_M controls interpolated reference mesh and the 2 × resolution nearest-support restriction. FIELD_TRACK_ID affects grouping; missing grouping may combine points. Reusing fitting matches for assessment is not independent validation.


## Implemented processing

Transform/extract valid points → nearest-reference matching within MAX_MATCH_DIST_M → compute mean(reference − ATL24) → add that shift to all eligible ATL24 levels → export metrics by depth bin and reference mesh → select the track with most matched points, sort by northing and plot/profile it. The figure title can call it longest; selection is by count and northing order, not an explicit maximum-geodesic-length search.

Equations and symbol definitions: [Methodology — Vertical alignment, tidal levels and correction](../Methodology.md). The normative branch is `processAlgorithm`; this manual does not infer accuracy from the method name.

## Outputs and interpretation

These are primary implemented filenames/templates, not a guarantee that every optional output exists. `<...>` denotes a source-derived substitution, not a literal directory name.

| Filename / template | Location | Contents and interpretation |
|---|---|---|
| ATL24_Aligned.shp | OUTPUT_FOLDER | Original attributes plus orig_z and aligned_z, rounded to four decimals, original vector geometry/CRS. |
| ATL24_MBES_DepthBand_Metrics.csv; ATL24_MBES_DepthBand_Metrics.xlsx | OUTPUT_FOLDER | Before/after matched-pair N/R²/RMSE/MAE/Bias/wMAPE by bin and overall; Excel optional. |
| MBES_Mesh.tif | OUTPUT_FOLDER | Linear reference mesh; Float32/-9999; unsupported cells beyond 2 × grid spacing excluded. |
| Fig_ATL24_vs_MBES_Track_Profile.png; ATL24_Longest_Track_Line.shp | OUTPUT_FOLDER | Selected-track level comparison and metric line with Track_ID/Length_m. |

### Declared QGIS output definitions

| Output key | Description | Type |
|---|---|---|
| OUTPUT_FOLDER | 📁 [9] Output Folder | outputFolder |

## Assumptions, limitations and common failures

No nearby pairs, sparse/collinear reference geometry breaking interpolation, real seabed mismatch across match distance, wrong level sign or local bias interpreted as a universal datum offset.


[Back to public tool inventory](../Tools.md)
