# 2.2 ICESat-2 Data Downloader (ATL24)

`sdb_tools:sliderule_icesat2_downloader` · 2. Data Acquisition & Datum

## Purpose and appropriate use

Query ATL24 bathymetric observations through SlideRule and apply the selected scientific filters. Use for reference acquisition, not as automatic validation of the reference levels.

## Data contract

AOI polygon, start/end dates, output feature sink; version/scenario/confidence/track/cycle/beam controls. Authenticated SlideRule GitHub access is needed. AOI is transformed to WGS84; inspect output coordinate CRS and height field provenance before modelling. ATL24 orthometric and ellipsoidal levels must not be interchanged.

Required/optional status below is the QGIS definition. Operational conditions in the interaction section take precedence when enabling a branch. Unknown scale, datum or CRS must be resolved from source metadata; the code cannot reconstruct missing provenance.

## Exact parameters

| Name | Interface description | Type | Default | Optional / advanced | Bounds or options / parent |
|---|---|---|---|---|---|
| INPUT | Input AOI (Shapefile/Polygon) | source | unset (None) | no | No explicit additional constraint exposed |
| ATL24_VERSION | ATL24 Product Version | enum | 0 | no | 0: Latest Available Release; 1: 003 (ATL03 Rel 007 — Released 2026-11-12); 2: 002 (ATL03 Rel 006); 3: 001 (Initial Archive Release) |
| SCENARIO | Scenario / Data Product | enum | 6 | no | 0: 1. Quick Access (All Data); 1: 2. Single Track (Requires RGT); 2: 3. Detailed Track (Classified); 3: 4. ATL03 Photons (Raw Data); 4: 5. ATL03 + YAPC (Cleaned Raw Data); 5: 6. ATL06 Surface Height; 6: 7. ATL24 Bathymetry (Filtered) |
| USE_CONF | Apply Confidence Filter? | boolean | false | no | No explicit additional constraint exposed |
| CONF_THRESHOLD | Confidence Threshold | number | 0.9 | yes | min 0.0; max 1.0 |
| TIME_START | Start Time (YYYY-MM-DD) | string | 2019-10-01 | no | No explicit additional constraint exposed |
| TIME_END | End Time (YYYY-MM-DD) | string | 2019-11-01 | no | No explicit additional constraint exposed |
| RGT | RGT | number | unset (None) | yes | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| CYCLE | Cycle | number | unset (None) | yes | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| BEAM | Beam | string | unset (None) | yes | No explicit additional constraint exposed |
| OUTPUT | Output Layer | vectorDestination | unset (None) | no | No explicit additional constraint exposed |

## Interactions and parameter selection

ATL24_VERSION index 0 requests latest; do not cite a fixed product version without checking returned metadata. SCENARIO and USE_CONF/CONF_THRESHOLD alter selection. Optional RGT/CYCLE/BEAM narrow coverage. The versioned product citation must match the actual returned release. The default date interval is in 2019 and must be changed deliberately for other periods.


## Implemented processing

Validate AOI and UTC date bounds → authenticate/fetch through SlideRuleProvider → apply shared ATL24 filters → record release/provider/timestamp provenance → write the selected point sink and log. A date-only end time includes the whole UTC day; future end times are capped at current UTC time. Nonmatching/empty results raise a processing error.

Equations and symbol definitions: [Methodology — Vertical alignment, tidal levels and correction](../Methodology.md). The normative branch is `processAlgorithm / SlideRuleProvider.fetch`; this manual does not infer accuracy from the method name.

## Outputs and interpretation

These are primary implemented filenames/templates, not a guarantee that every optional output exists. `<...>` denotes a source-derived substitution, not a literal directory name.

| Filename / template | Location | Contents and interpretation |
|---|---|---|
| User-selected OUTPUT destination | OUTPUT | Point vector with available acquisition fields acq_datetime/acq_date/acq_year/acq_month, scientific attributes and retrieval provenance. |
| <output_stem>_log.txt | Beside OUTPUT when file-backed | Query/filter log; temporary fallback icesat2_downloader_log.txt under sliderule_qgis_temp. |

### Declared QGIS output definitions

| Output key | Description | Type |
|---|---|---|
| OUTPUT | Output Layer | outputVector |

## Assumptions, limitations and common failures

Missing/expired authorization, invalid AOI/time order, no tracks in period, filter-selected empty data, unavailable service/version and coordinate/height interpretation mistakes. Live auth was not exercised by this documentation task; never include tokens in example reports.


[Back to public tool inventory](../Tools.md)
