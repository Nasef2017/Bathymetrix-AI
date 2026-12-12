# 2.4 Tidal Datum Converter

`sdb_tools:tidal_datum_converter` · 2. Data Acquisition & Datum

## Purpose and appropriate use

Apply the implemented constituent-amplitude tidal-level offset between selected datum labels. Use with explicit acknowledgement that this is an approximation, not a full harmonic extremum or local chart-datum solution.

## Data contract

Point source, numeric height/level field, output sink. GOT4.10c directory may use native default/auto-download or explicit custom directory; FES2014 requires its ocean_tide folder. Amplitudes are read from NetCDF with cm/m handling; levels are in metres. Point geometry is transformed to EPSG:4326 for grid lookup, output retains input geometry CRS.

Required/optional status below is the QGIS definition. Operational conditions in the interaction section take precedence when enabling a branch. Unknown scale, datum or CRS must be resolved from source metadata; the code cannot reconstruct missing provenance.

## Exact parameters

| Name | Interface description | Type | Default | Optional / advanced | Bounds or options / parent |
|---|---|---|---|---|---|
| INPUT | Input Point Layer | source | unset (None) | no | No explicit additional constraint exposed |
| HEIGHT_FIELD | Height/Depth Column | field | unset (None) | no | parent INPUT |
| MODEL_ENGINE | Tidal Model Engine | enum | 0 | no | 0: GOT4.10c (NASA GSFC - Automated / Offline); 1: FES2014 (Local ocean_tide Folder) |
| SOURCE_DATUM | Source Datum (Input) | enum | 3 | no | 0: HAT  (Highest Astronomical Tide); 1: MHWS (Mean High Water Springs); 2: MHWN (Mean High Water Neaps); 3: MSL  (Mean Sea Level); 4: MLWN (Mean Low Water Neaps); 5: MLWS (Mean Low Water Springs); 6: MLLW (Mean Lower Low Water); 7: LAT  (Lowest Astronomical Tide) |
| TARGET_DATUM | Target Datum (Output) | enum | 7 | no | 0: HAT  (Highest Astronomical Tide); 1: MHWS (Mean High Water Springs); 2: MHWN (Mean High Water Neaps); 3: MSL  (Mean Sea Level); 4: MLWN (Mean Low Water Neaps); 5: MLWS (Mean Low Water Springs); 6: MLLW (Mean Lower Low Water); 7: LAT  (Lowest Astronomical Tide) |
| FES_FOLDER | Select FES2014 'ocean_tide' Folder (Required for FES2014) | file | unset (None) | yes | All files (*.*) |
| CUSTOM_MODEL_DIR | Custom GOT4.10c Directory (Optional) | file | unset (None) | yes | All files (*.*) |
| AUTO_DOWNLOAD | Auto-download GOT4.10c if missing? | boolean | true | no | No explicit additional constraint exposed |
| OUTPUT | Transformed Layer | sink | unset (None) | no | No explicit additional constraint exposed |

## Interactions and parameter selection

MODEL_ENGINE selects GOT versus FES inputs; AUTO_DOWNLOAD applies to GOT availability. SOURCE_DATUM/TARGET_DATUM indices select offsets. Selecting identical datums yields zero arithmetic shift but still requires valid grids. Missing constituents count as zero and a partially loaded model can proceed; check loaded constituent list/units in the log.


## Implemented processing

Locate/download verified constituent grids → load named amplitude fields and coordinate axes → map point to grid coordinate, searching nearby positive wet amplitudes where needed → compute source/target amplitude-based offsets → add their difference to input level → append shift/final attributes. All explicit datum equations and limitations are in Methodology.

Equations and symbol definitions: [Methodology — Vertical alignment, tidal levels and correction](../Methodology.md). The normative branch is `processAlgorithm`; this manual does not infer accuracy from the method name.

## Outputs and interpretation

These are primary implemented filenames/templates, not a guarantee that every optional output exists. `<...>` denotes a source-derived substitution, not a literal directory name.

| Filename / template | Location | Contents and interpretation |
|---|---|---|
| User-selected OUTPUT destination | OUTPUT | Point layer with original fields plus Shift_Applied_m and Final_Level in metres. No fixed output filename. |
| GOT4.10c model cache | Native configured model location | Optional verified downloaded NetCDF inputs, not a scientific result raster. |

### Declared QGIS output definitions

| Output key | Description | Type |
|---|---|---|
| OUTPUT | Transformed Layer | outputVector |

## Assumptions, limitations and common failures

No readable grids, incomplete constituent sets, missing/misidentified units, coast/land fallback, coordinate or sign mistakes and treating amplitude sums as independently validated LAT/HAT surfaces. Downloads are integrity-checked but integrity does not validate scientific datum accuracy.


[Back to public tool inventory](../Tools.md)
