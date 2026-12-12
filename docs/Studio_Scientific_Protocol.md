# Scientific workflow — v9.0

The method background is [Nasef et al. (2026)](https://doi.org/10.3390/rs18234182). The settings below describe the current plugin. See [workflow differences](Protocol_Differences.md).

## Inputs and features

Use physical surface reflectance. Keep source scale, NoData, CRS and height datum records.

For each band, `L = ln(max(1000 × SR, 0.0001))`.

- Sentinel-2: 12 log bands, five log ratios and NDWI: **18 features**.
- Landsat: seven log bands, the same five ratios and NDWI: **13 features**.
- Log ratios: Blue/Green, Blue/Red, Coastal/Green, Green/NIR and Red/NIR, using the log values.
- `NDWI = (Green − NIR)/(Green + NIR)`, using reflectance.

Point sampling and map prediction use the same `03_Feature_Stack.tif`. Invalid features stay NoData. Resampling does not add spatial detail.

## Points and models

The optional point screen uses a quadratic RANSAC trend and a Huber 3-sigma envelope. Automatic-RANSAC feature selection uses inlier Pearson correlation, with threshold `max(0.30, mean(nonzero |r|) − std(nonzero |r|))`.

Filtering and feature selection occur **before** the spatial split. Their model scores are internal results.

Five KMeans groups use seed 42 and ten initializations. One group is held out; four groups support tuning. There are up to 20 random trials per model. Available candidates include 14 base families and three Top-3 ensembles. Missing or failed models are recorded. Current stacking uses development-fit predictions, not out-of-fold predictions.

Supported models use source confidence weights. In-situ points use weight 1. Toolbox sampling excludes missing or nonfinite heights before pixel aggregation.

## Model ranking

The composite score uses R², RMSE, wMAPE, absolute Bias and MAE. Their weights are **35/30/20/15/15**, divided by 115.

Metrics are scaled across candidates: higher R² is better; lower error is better. A constant metric gives the same contribution to every candidate. The weighted score ranges from 0 to 100.

Twenty rounds vary weights by ±35%. Models are ranked by wins, mean score, initial score, then R². Scores and win rates are **not accuracy percentages**.

`RMSE = sqrt(mean((p−y)²))`; `MAE = mean(|p−y|)`; `Bias = mean(p−y)`; `wMAPE = 100 × sum(|p−y|)/sum(|y|)`.

The current helper returns zero when the wMAPE denominator is zero. Do not treat that value as proof of accurate predictions.

## Maps

The winner is refitted on all retained period points. Existing median and slope-cleaning options remain. Temporal fusion is the valid-value pixel-wise **Median of all accepted period maps**. Studio has **no sunglint correction**.

See [Key References](Key_References.md) and [validation limits](Validation_and_Limitations.md).

## How to interpret each phase

- **Preprocessing:** review the accepted OSW boundary and the feature-stack recipe. The optical signal must contain usable depth information. Masking is not a guarantee of accuracy.
- **Filtering:** retained and rejected reference points are recorded. A rejected point is not necessarily an erroneous survey measurement; it may be inconsistent with the selected optical model.
- **Model development:** use the benchmark table to compare candidates. A high internal score or stability win rate is not an independent accuracy result.
- **Fusion:** compare the aggregate with each accepted period and review valid pixel coverage. Do not equate differences among predictions with validated uncertainty.
- **Correction:** choose controls that are independent of the final validation dataset. A correction surface is additive and is not a standalone depth raster.
- **Validation:** compare raw, aggregate and corrected predictions against compatible independent observations wherever available. Report sample count, depth range, sign convention and datum.

## Interpreting metrics

R² describes the fit to reference observations and can be negative; RMSE and MAE are in metres when depths are in metres; Bias is signed under the implemented residual convention; wMAPE is a percentage relative to the sum of absolute reference values. Report all metrics with their valid sample count. If metrics use different reference support, rankings may not be comparable.
