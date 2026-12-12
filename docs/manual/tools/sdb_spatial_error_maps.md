# 4.3 Spatial Error Map Generator (Before vs. After)

`sdb_tools:sdb_spatial_error_maps` · 4. Post-Processing & Dynamics

## Purpose and appropriate use

Map signed and absolute differences between SDB and an interpolated reference mesh, optionally before and after correction.

## Data contract

Reference point vector/level field, required before raster, optional after raster, colour limit and output folder. At least 10 valid reference points are required. All vertical levels must share datum/sign/units. Before/after rasters must already have identical grid geometry and CRS; the optional after branch does not explicitly warp it to the before grid.

Required/optional status below is the QGIS definition. Operational conditions in the interaction section take precedence when enabling a branch. Unknown scale, datum or CRS must be resolved from source metadata; the code cannot reconstruct missing provenance.

## Exact parameters

| Name | Interface description | Type | Default | Optional / advanced | Bounds or options / parent |
|---|---|---|---|---|---|
| INPUT_MBES_PTS | 📉 [1] MBES Ground Truth Points (Full or Selected Zones) | vector | unset (None) | no | No explicit additional constraint exposed |
| FIELD_MBES_DEPTH | 📉 [2] MBES Depth Field | field | Final_Leve | no | parent INPUT_MBES_PTS |
| INPUT_P3_MAP | 🗺️ [3] SDB Map — Before Correction (Phase 03 / Aggregated) | raster | unset (None) | no | No explicit additional constraint exposed |
| INPUT_P4_MAP | 🗺️ [4] SDB Map — After Correction (Phase 04) [Optional] | raster | unset (None) | yes | No explicit additional constraint exposed |
| COLOR_LIMIT_M | 🎨 [5] Symmetric Colorbar Limit ± (meters, 0 = Auto 98th percentile) | number | 2.0 | no | min 0.0; max 20.0 |
| OUTPUT_FOLDER | 📁 [6] Output Folder | folderDestination | unset (None) | no | No explicit additional constraint exposed |

## Interactions and parameter selection

INPUT_P4_MAP enables after products. COLOR_LIMIT_M changes visualization only (positive sets a fixed symmetric range; zero/automatic uses the before-error percentile rule), not computed errors. Spatial limits use the before grid; do not use colour stretching as evidence of lower numerical error.


## Implemented processing

Transform reference points to the before raster CRS → linearly interpolate a mesh on the raster grid within reference bounding support → remove cells farther than 2 × pixel spacing from reference samples → calculate SDB minus mesh and absolute values → export point residuals against actual point levels → draw symmetric-colour comparison and QML styles. The mesh-raster error is not the same sample population as direct point errors.

Equations and symbol definitions: [Methodology — Model development, selection and uncertainty](../Methodology.md). The normative branch is `processAlgorithm`; this manual does not infer accuracy from the method name.

## Outputs and interpretation

These are primary implemented filenames/templates, not a guarantee that every optional output exists. `<...>` denotes a source-derived substitution, not a literal directory name.

| Filename / template | Location | Contents and interpretation |
|---|---|---|
| MBES_Mesh.tif | OUTPUT_FOLDER | Interpolated reference elevations on before grid; Float32/-9999. |
| Spatial_Signed_Error_Before.tif; Spatial_Abs_Error_Before.tif | OUTPUT_FOLDER | SDB minus reference mesh and absolute difference in metres. |
| Spatial_Signed_Error_After.tif; Spatial_Abs_Error_After.tif | OUTPUT_FOLDER | Conditional after-grid differences on the same reference mesh. |
| MBES_Spatial_Error_Points.shp | OUTPUT_FOLDER | MBES_Z/P3_Z/Err_Before/P4_Z/Err_After; unavailable after values can be -9999. |
| Fig_Spatial_Error_Maps.png; Spatial_Error_Map_Log.txt; associated .qml files | OUTPUT_FOLDER | Comparison image, runtime log and map styling. |

### Declared QGIS output definitions

| Output key | Description | Type |
|---|---|---|
| OUTPUT_FOLDER | 📁 [6] Output Folder | outputFolder |

## Assumptions, limitations and common failures

Sparse/collinear reference points, insufficient overlap, differing before/after grid dimensions or transform, wrong vertical reference and mesh interpolation interpreted as observed error everywhere.


[Back to public tool inventory](../Tools.md)
