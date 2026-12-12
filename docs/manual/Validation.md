# Scientific validation and interpretation limits

The method background is the published study by Nasef et al. (2026), [Multi-Temporal Sentinel-2/ICESat-2 Bathymetry Using Post-Inversion Aggregation and Spatial Residual Correction](https://www.mdpi.com/2072-4292/18/23/4182), DOI [10.3390/rs18234182](https://doi.org/10.3390/rs18234182). Cite the study for its scientific analysis and the installed software version for the implementation used. Current Studio and Toolbox settings differ in defined places; see [Methodology](Methodology.md) and the per-tool parameter tables.

## Define the assessment population

Identify whether observations are used for training, model selection, correction or final independent validation. Record survey/acquisition dates, depth range, CRS, vertical reference, sign, units and valid sample count. Assess spatial and depth coverage: a large sample concentrated on one track does not describe the entire map.

Evaluate initial and corrected maps against the same compatible reference population wherever possible. Reference interpolation produces estimated levels between observations; mesh comparisons and direct point residuals should be reported separately. A correction control cannot establish independent improvement at that same control location.

## Read the metrics together

RMSE and MAE measure error magnitude in target units; Bias is signed prediction-minus-reference. R² measures explained variation relative to the assessed sample and can be negative. wMAPE relates absolute error to total absolute reference level and becomes problematic near zero total depth. Always interpret metrics with sample count and depth distribution.

Inspect residuals by depth and location, not only a global statistic. Phase 05 uses absolute-depth bins of 0–5, 5–10, 10–15, 15–20, 20–30, 30–50 and 50–100 m and needs at least five observations in a reported bin. Missing external validation or fewer than five usable validation pairs activates the documented training-point fallback; check the processing log before describing the resulting metrics as independent.

## Model-selection scores and uncertainty

Composite scores and weight-sensitivity wins compare candidates under the implemented ranking scheme. They are not percent accuracy or a probability that a map is correct. Studio QC/feature selection precedes the spatial split, and stacking uses development-fit predictions; include these details when reporting the evaluation design.

Empirical uncertainty maps depend on the implemented fitted-residual or other estimator. A factor of 1.96 does not alone establish empirical interval coverage. Evaluate uncertainty on independent observations where uncertainty calibration is part of the scientific objective.

The report's IHO comparison evaluates an implemented vertical-error proxy against selected TVU formulas. Complete IHO survey compliance also involves other requirements; use the printed result as the stated vertical diagnostic rather than a certification decision.

## Data and geographic limitations

Optical depth sensitivity varies with attenuation, turbidity, bottom properties, illumination, surface condition and sensor characteristics. A common depth cutoff cannot guarantee comparable quality across every scene. Verify masks against imagery and suitable observations; processing eligibility is not field confirmation of the bottom signal.

Vertical offsets can reflect datum, survey bias, spatial mismatch or temporal seabed change. Amplitude-sum tidal level offsets are an implemented approximation and require suitable interpretation; they are not a full phase-resolved tidal prediction. Mean-shift correction likewise does not replace a documented vertical-reference transformation.

Change analysis needs co-registration, compatible levels/signs and metre-based pixel area. Misregistration, seasonal optics or differing prediction support can appear as morphological change. The implemented noise-floor/depth filtering, opening and sign inference determine which changes enter volumes. Document those controls with the resulting period and eligible area.

## Reporting a successful application

Report the installed version, chosen workflow, acquisition periods, source products, band/feature recipe, reference roles, selected controls and masks, effective model-selection/correction settings, prediction support, validation design and metric sample counts. Preserve the logs and provenance associated with the accepted output. These details allow readers to understand the analysis without disclosing private input datasets.
