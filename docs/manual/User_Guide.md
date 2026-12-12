# Task-oriented user guide

## Prepare suitable observations

Use surface-reflectance imagery with known sensor, acquisition date, scaling/offset, valid-data definition and band order. Do not model from an RGB screenshot or a display stretch. A reflectance composite, a feature stack, a depth raster and a correction surface are different data products. Reprojecting a 30 m source to 10 m does not create 10 m detail.

The default band numbers describe a particular input order, not every file named Sentinel-2 or Landsat. Open raster properties and compare band descriptions with the parameter table. In Toolbox these are one-based raster-band indices; enum options are zero-based indices. Set the coastal/blue/green/red/NIR/SWIR parameters explicitly for an unfamiliar stack. The Phase 02 numerator/denominator refer to the supplied stack's bands: do not assume band 2/3 still mean physical Blue/Green after changing feature selections.

Inspect AOI overlap, valid pixel coverage, clouds/shadows, shoreline mixed pixels, turbidity, glint and the distribution of reference observations. NOAA Kd490 ranking is a broad water-clarity aid, not evidence that every pixel has a detectable bottom. A water mask identifies selected water-like pixels; an OSW mask is a modelled candidate optical domain. Neither guarantees bathymetric validity. Review alternatives against imagery and independent observations rather than accepting a method because its label says recommended.

## Establish coordinates, levels and reference roles

Use valid horizontal CRS metadata. Projected metre units are needed for metre-based distance, slope and area calculations; longitude/latitude degrees cannot be used as metres. Input transformation support does not excuse wrong or missing CRS labels. Some sampling routines try raw coordinates before transforming and contain axis-order fallbacks: visually confirm alignment and inspect out-of-bounds counts.

Training targets define Toolbox depth/elevation units and vertical reference. No generic EGM2008 conversion is imposed by selecting a depth field. This release commonly expects underwater elevations to be negative; leaving REMOVE_POSITIVES enabled with positive-down targets can delete valid predictions. Align sign, units and datum before modelling. A uniform empirical shift fitted from overlapping soundings does not establish a universal geoid or chart-datum transformation. See [Methodology](Methodology.md) for exact datum equations and [Studio](Studio.md) for imported-point handling.

Keep training, correction controls and final independent validation observations distinct. Record reuse explicitly. A spatial split reduces some dependence but does not make preprocessing performed on all labels independent. Coverage across depth, bottom types, periods and geography matters as much as raw point count.

## Process one scene

Run Phase 01 separately first. Compare land/water and shallow-water masks to imagery. Inspect `03_Feature_Stack.tif` band descriptions, grid and valid cells. Changing a mask may exclude all reference observations. Phase 02 requires at least 20 eligible observations and excludes zero-valued depths in its initial extraction. Inspect retained/rejected counts and the relationship diagnostics before passing cleaned observations to modelling.

Run Phase 03 using the correct target and confidence field; select available model families and review reported exclusions. Set split/CV, feature selection, search budget and cleanup deliberately. Check the actual input-point export, selected features, benchmark, winning model, prediction footprint and warnings. A successful model export or high R² on internal selection data does not establish accuracy beyond the sampled domain.

Use Phase 04 only when appropriate correction/adaptive observations exist. Its mathematical mean/spatial correction branch differs from a feature-stack ML retraining branch; selected stack components and correction flags interact. Compare corrected and initial maps with the same independent support before preferring one. Phase 05 accepts optional external validation; absence of such observations must be reported. Open the text summary, sampled-data table, depth-stratified results and diagnostics together.

The Single-Scene Masterflow orchestrates these stages using its own defaults. For a reproducible run, save its complete parameter dictionary. Do not assume its median default (5) matches standalone Phase 03/04 defaults (3), or that enabled Stage 4/validation inputs are optional in practice just because the widget is optional.

## Process multiple scenes or years

SpatioSpectral runs separate per-scene inversions and combines selected depth maps. Use one explicit spatial/vertical reference and review each scene before aggregation. Fusion uses the first raster's grid; other rasters may be bilinearly resampled. Weighted fusion uses internal score-derived weights and is not an independently calibrated uncertainty estimate. “Max (Deepest)” / “Min (Shallowest)” select by absolute magnitude while preserving the selected value's sign.

Spatiotemporal scans year directories such as `2023/` and `2024/`, assembles a joint model with year as a predictor and generates yearly surfaces. It is not the same operation as a median of independent scene predictions. Its field defaults include `Field_3`, unlike the `ortho_h` default in several other tools. The scanner can select the first eligible image/vector when ambiguous: keep one clearly named intended dataset per role/year and inspect discovery logs before interpreting results.

The public post-SpatioSpectral tool supports fusion and scenario benchmark modes. Its scenario implementation exists in `SDB_08_Temporal_Scenario_Benchmark.py` but is not a separately registered sixteenth public tool. Record the mode, scene membership, common-point support and validation roles; do not report a comparison on changing point subsets as an unchanged-support experiment.

## Assess changes and errors

For Coastal Dynamics, supply the expected year-folder/map naming structure and inspect which rasters were discovered. Ensure co-registration, metre-based area, consistent datum and a confirmed sign convention. Confirm whether comparison is sequential, baseline or overall trend. The change raster stores metres; volumes are sums multiplied by pixel area and are reported in m³. A detected change alone does not establish sediment transport direction, dredging cause or habitat identity.

Spatial Error Maps interpolate the reference soundings to a mesh and compare on that support. Reference interpolation is not a measurement at every cell. The optional after raster is read as an array against the before grid without an explicit alignment warp in that branch: supply the same dimensions, transform and CRS. Use the same soundings and support for fair before/after interpretation.

## Recognize completion

Check the final processing status, warnings, output return paths and nonempty valid coverage. Optional plotting, uncertainty or Excel export failures can leave a completed primary output. Inspect CSV row counts and finite metrics; check that HTML-linked images exist. In Studio require `status.json` to report complete and the accepted result to point to the intended run. A partial directory after Cancel is not a completed map. Keep logs, parameter/provenance records and original data with results.
