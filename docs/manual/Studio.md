# Studio workflow and controls

Studio provides a guided interface for the scientific processing engine. Its stages are Study area, Water clarity, Imagery & sources, Reference points, Shallow water, Processing, Control points, and Reports & validation. Choose the intended inputs and accept reviewed products before moving to dependent stages.

## Study area and water clarity

Draw or import the study polygon and check its extent and processing UTM CRS. Select the study period. Review NOAA VIIRS monthly Kd490 ranking and valid coverage to identify suitable periods; Kd490 is an attenuation coefficient in m⁻¹, not a depth observation or a local guarantee of optical suitability. Inspect the imagery itself for clouds, turbidity, glint and bottom visibility.

## Imagery and sources

Search the supported services or import compatible local imagery/composites. Confirm the sensor, date, band roles, physical reflectance scale and NoData. Review monthly composites and retain the intended periods. RGB previews and map display changes do not alter the scientific source values. Complete spectral preparation before processing; an RGB-only preview does not supply every predictor band.

## Reference points

Choose ICESat-2 acquisition through SlideRule or local InSitu reference points. For SlideRule, use the header connection status and the documented GitHub authentication route. Review the query dates, downloaded confidence threshold, spatial coverage and available observations before accepting. A date-only end selection applies to the relevant acquisition interval; inspect the saved point review and query provenance.

For local points, select the coordinate and level fields, explicit CRS, vertical reference and sign convention. CSV inputs require coordinate fields and CRS. The implemented normalization options are signed elevation, positive-down depth and automatic underwater sign handling. Positive-down values are negated; automatic underwater handling uses minus the absolute value. InSitu training weights equal one, and ICESat-style confidence/date filtering is disabled for that source kind. Review import audit/rejected rows and conversion provenance.

Studio writes signed-elevation/EGM2008 tags in Stage 3. Imported/control routes using MSL do not apply an additional geoid-to-EGM2008 separation. Check the selected vertical route and provenance before combining sources; a raster tag records the software's target convention and cannot supply missing survey datum information.

## Shallow water

Generate and review water/OSW candidates for accepted imagery. Inspect boundaries on the source image and choose the intended processing domain. Accept the selected products before processing. Changing a domain or source selection invalidates dependent results and requires review again. These masks define prediction support; they are not independent bathymetric measurements.

## Processing controls

| Control | Default | Options/range | Effect |
|---|---|---|---|
| B2/B3 point data filter | On | On/Off | Per-composite Huber-variance screening; changing it requires new training. Valid features/domain checks remain active when Off. |
| Spatial median | 3 × 3 | 3 × 3, 5 × 5, 7 × 7 | Spatial smoothing of each monthly predicted map. This is distinct from fusion across periods. |
| Slope limit | 35° | 0–90°, one decimal | Excludes steep cells using the implemented slope operation. Zero disables this slope path. |
| Download minimum confidence | 0.90 | 0–1, step 0.01 | ICESat download eligibility; separate from later review filtering. |
| Review confidence | 0.90 at initialization | 0–1; review slider maps the available confidence interval | Changes accepted ICESat point selection. Inspect current review state and source threshold. |

Studio uses the sensor-specific log-feature recipe and Median fusion of all accepted period SDB maps. Sunglint correction is disabled in this workflow. The model-development settings are specified in [Methodology](Methodology.md); Toolbox options should not be assumed to apply to Studio.

Start processing and monitor the phase/status display and Process Log. Open the accepted Combined Median map or an individual final monthly map from the output selector. The map legend describes displayed values; changing display style does not change calculated elevations. When only median/slope controls change, “Apply filters · reuse raw SDB” can reuse the existing raw predictions. Review the newly generated final map and its recorded filtering settings.

Median smoothing does not remove the original invalid footprint. The slope filter estimates derivatives using nearest-valid filling, then keeps only originally valid eligible cells. Stair-stepped shoreline boundaries are therefore compatible with a functioning median/slope pipeline. Compare raw, median and final products rather than judging filter execution from a rendered boundary alone.

## Control-point correction

Select the accepted Combined Median or a final monthly Stage 3 baseline. Add control observations, map coordinate/level fields, select the sign/datum route and confirm metre units. Review the valid control/raster pairs before correction. Mean Vertical Shift and Spatial correction (GPR/RBF) are initially enabled; at least one must be selected. At least five valid pairs are required by Studio correction.

Preview the candidate correction, inspect paired residuals and accept the intended result. Distinguish the corrected SDB from total correction, constant mean-shift and spatial residual surfaces: only a corrected SDB is a full bathymetric prediction. Controls used in correction should be identified as calibration data when interpreting later validation.

## Reports, storage and project lifecycle

Select validation observations and compatible datum/sign settings. Review sampled pairs, summary metrics, depth coverage, plots and any fallback messages. Export the intended map/report products together with their provenance and linked resources.

New Studio projects use the phase-first [output layout](Outputs.md). Existing unmarked projects retain their paths. Open the saved project file normally; the application opens supported older project data through its native compatibility readers. Incomplete point metadata is reported as a load error rather than allowing a Qt callback to fail during restoration.

Pause requests take effect at supported checkpoints. Wait for the actual Paused state, then Resume or Cancel. A third-party fit/read may need to return before pausing. Safe data checkpoints can be reused when inputs remain compatible; unsupported fitted objects are recomputed. Cancelled partial products are not complete outputs. Keep the project and checkpoint data together for supported reopening/resume.

Reset is scoped to the selected step and marks dependent results stale for review. Step 2 includes its monthly/imported composites. Confirm the listed owned outputs before committing; original external source files are not a substitute for project-managed products. The transaction supports recovery if interrupted. See [Troubleshooting](Troubleshooting.md) for missing/stale results.

The map uses OSM-based services with the required attribution; availability depends on network and rendering support. A QGIS canvas fallback is available when the web map renderer is unavailable. Eight interface languages are supported: English, Arabic, French, Kiswahili, Japanese, Chinese, Italian and Greek.
