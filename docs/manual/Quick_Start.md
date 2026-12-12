# Quick start

This guide follows the implemented public v9.0 workflow. Use the [parameter reference](Tools.md) for the exact names, defaults and options in each tool.

## 1. Select the workflow

Open Bathymetrix-AI Studio for a guided project, or the Bathymetrix-AI Processing provider for the 15 public tools. Choose Single-Scene for one scene, SpatioSpectral for separate scene inversions followed by fusion, or Spatiotemporal for a joint model with a year predictor. These workflows have different settings; select the one matching the intended scientific analysis.

## 2. Prepare inputs

Select georeferenced surface-reflectance imagery with known sensor, date, band order, scale/offset and NoData values. Check that the imagery contains useful bottom information. Select reference points with a numeric level field, known coordinate CRS, metre units, vertical reference and sign convention. Set aside independent observations for final accuracy assessment when available. Confirm overlap and inspect cloud, shadow, glint and optical depth limitations.

## 3. Inspect preprocessing

In Phase 01, map Coastal/Blue/Green/Red/NIR/SWIR to the input's actual bands. Select the water/OSW method and inspect the generated masks against the image. Review 03_Feature_Stack.tif band descriptions, valid coverage and CRS. The Toolbox and Studio do not use identical sunglint and feature settings.

## 4. Review reference filtering

In Phase 02, select the intended numerator/denominator bands and target field. Inspect retained/rejected points and the trend/variance/envelope diagnostics. Candidate counts in the log distinguish points rejected before fitting from fitted-trend outliers. A rejected optical-model point is not automatically an erroneous survey measurement.

## 5. Fit and inspect the map

In Phase 03, select the correct target/weight fields, model families, feature-selection mode, search budget and internal evaluation controls. Inspect the benchmark, actual model-input points, selected features and returned OUTPUT_DEPTH_MAP. Confirm sign conventions before using positive-value removal. Median and slope cleaning are separate operations; compare their products and settings.

## 6. Refine and validate

Use Phase 04 when appropriate controls and correction assumptions are available. Compare initial/corrected results on compatible support. In Phase 05 select separate validation observations where available, then inspect the sampled-pair table, depth-band metrics, summary and plots. If fewer than five usable validation pairs exist, the current reporting routine falls back to training-point evaluation; the log identifies this route.

## 7. Confirm completion and preserve provenance

Check the final status, warnings, returned paths and nonempty valid raster coverage. Confirm units, datum, sign, mask and grid; inspect metric sample counts and report links. Save settings, logs and source metadata with the results. In Studio, use the accepted run and completed status, then the report/export controls. A cancelled run's partial folder is not a completed product.

Continue with the [task-oriented guide](User_Guide.md), [Studio reference](Studio.md), [outputs](Outputs.md) and [verification record](Validation.md).
