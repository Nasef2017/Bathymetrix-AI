# 2.1 Satellite Imagery Downloader (Sentinel-2A & Landsat-8/9)

`sdb_tools:sentinel2_imagery_downloader` · 2. Data Acquisition & Datum

## Purpose and appropriate use

Find and prepare Sentinel-2A or Landsat-8/9 surface-reflectance scenes or temporal median composites over an AOI.

## Data contract

At least one AOI polygon or extent, date interval and output directory. The polygon takes precedence if both are supplied. AOI is transformed to WGS84 for STAC search; output uses a selected projected target grid. Verify source scale/offset and returned metadata; physical reflectance is dimensionless. No vertical datum applies to reflectance/masks.

Required/optional status below is the QGIS definition. Operational conditions in the interaction section take precedence when enabling a branch. Unknown scale, datum or CRS must be resolved from source metadata; the code cannot reconstruct missing provenance.

## Exact parameters

| Name | Interface description | Type | Default | Optional / advanced | Bounds or options / parent |
|---|---|---|---|---|---|
| AOI_POLYGON | Area of Interest Polygon (Vector Layer) | source | unset (None) | yes | No explicit additional constraint exposed |
| AOI_EXTENT | Area of Interest Extent (Alternative if Polygon layer not used) | extent | unset (None) | yes | No explicit additional constraint exposed |
| MODE | Operational Mode | enum | 0 | no | 0: 1. Single Scene (Best Available Scene); 1: 2. Temporal Median Composite (Multi-Scene Stack) |
| START_DATE | Start Date (YYYY-MM-DD) | string | 2023-06-01 | no | No explicit additional constraint exposed |
| END_DATE | End Date (YYYY-MM-DD) | string | 2023-06-30 | no | No explicit additional constraint exposed |
| MAX_CLOUD | Maximum Scene Cloud Cover (%) | number | 10.0 | no | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| PLATFORM | Satellite Platform Filter | enum | 0 | no | 0: Sentinel-2A; 1: Landsat-8; 2: Landsat-9; 3: Landsat-8 & Landsat-9 (Combined) |
| MIN_COVERAGE | Minimum AOI Spatial Coverage (%) | number | 50.0 | no | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| MAX_SCENES | Maximum Number of Scenes to Query | number | 20 | no | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| TARGET_RES | Target Spatial Resolution | enum | 0 | no | 0: Optimal Sensor Resolution (10m for S2A, 30m for Landsat); 1: 10 meters; 2: 20 meters; 3: 30 meters |
| WATER_ONLY | Water-Only Output (Mask Land Pixels to NoData) | boolean | false | no | No explicit additional constraint exposed |
| WATER_METHOD | Water Masking Method | enum | 0 | no | 0: Smart Hybrid (SCL/QA + NDWI/MNDWI + Cloud Mask); 1: SCL / QA_PIXEL Water Classification Only; 2: NDWI Spectral Mask (Green - NIR); 3: MNDWI Spectral Mask (Green - SWIR1) |
| WATER_MODE | Water Mask Strictness / Sensitivity | enum | 0 | no | 0: Permissive (Coastal & Turbid Reef Friendly); 1: Strict (High-Consensus Only) |
| WATER_OCCURRENCE_THRESHOLD | Temporal Water Occurrence Threshold (%) [Composite Only] | number | 50.0 | no | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| SAVE_QUALITY_RASTERS | Export Ancillary Quality Rasters (Valid Count, Temp Std, Water Occurrence) | boolean | true | no | No explicit additional constraint exposed |
| OUTPUT_DIR | Output Directory | folderDestination | unset (None) | no | No explicit additional constraint exposed |
| LOAD_LAYERS | Automatically Load Output Rasters into QGIS Map Canvas | boolean | true | no | No explicit additional constraint exposed |

## Interactions and parameter selection

MODE changes single-scene versus composite operations. PLATFORM indices identify Sentinel-2A, Landsat-8, Landsat-9 or combined Landsat; requested legacy 2B/2C strings fall back to 2A in code. TARGET_RES resamples sources without adding detail. WATER_ONLY, WATER_METHOD, WATER_MODE and occurrence threshold determine masks; SAVE_QUALITY_RASTERS gates count/std products. LOAD_LAYERS affects QGIS display, not science.


## Implemented processing

Validate AOI/date/platform → search STAC → filter cloud/coverage/count → read source bands and scale to physical reflectance → align/clip → process a scene or valid-value temporal median → optional water-only masking/quality rasters → save metadata and optionally load layers.

Equations and symbol definitions: [Methodology — Reflectance features and masks](../Methodology.md). The normative branch is `process_single_scene / process_temporal_median_composite`; this manual does not infer accuracy from the method name.

## Outputs and interpretation

These are primary implemented filenames/templates, not a guarantee that every optional output exists. `<...>` denotes a source-derived substitution, not a literal directory name.

| Filename / template | Location | Contents and interpretation |
|---|---|---|
| <clean_base>_<mode_str>.tif | OUTPUT_DIR | Single-scene prepared reflectance; exact substituted names follow source metadata. |
| <prefix>_<start>_<end>_<mode_tag>.tif | OUTPUT_DIR | Temporal median reflectance, not bathymetry. |
| <prefix>_<start>_<end>_ValidCount.tif; _TemporalStd.tif; _WaterOccurrence.tif; _WaterMask.tif | OUTPUT_DIR | Conditional quality/support products. Each suffix replaces the final suffix of the same prefix/date stem; counts, reflectance std, water occurrence and mask have different units. |
| <prefix>_<start>_<end>_Processing_Metadata.json | OUTPUT_DIR | Acquisition/processing provenance; single-scene variant includes scene date and ID. |

### Declared QGIS output definitions

| Output key | Description | Type |
|---|---|---|
| OUTPUT_DIR | Output Directory | outputFolder |
| OUTPUT_RASTER | Primary Reflectance GeoTIFF | outputRaster |

## Assumptions, limitations and common failures

No eligible scenes, wrong AOI/date, cloud/coverage limits too strict, STAC/asset/network failures, certificate-chain/proxy errors and insufficient valid composite observations. Do not disable certificate verification; distinguish network failure from an empty scientifically eligible result.


[Back to public tool inventory](../Tools.md)
