# Bathymetrix-AI v9.0 user and scientific manual

Bathymetrix-AI is a QGIS toolkit for Satellite-Derived Bathymetry and coastal dynamics. It combines multispectral surface reflectance with ICESat-2 or other reference observations to support bathymetric modelling, post-inversion aggregation, spatial refinement and scientific assessment.

This manual describes the latest supplied public v9.0 release for QGIS 4.x and bundled Python 3.12. It covers the guided Studio workflow and all 15 public Processing tools, with exact tool-specific parameter names, defaults, ranges and options.

The scientific background is [Nasef et al. (2026), Multi-Temporal Sentinel-2/ICESat-2 Bathymetry Using Post-Inversion Aggregation and Spatial Residual Correction](https://www.mdpi.com/2072-4292/18/23/4182), DOI [10.3390/rs18234182](https://doi.org/10.3390/rs18234182). Use the workflow/settings described here when reporting this software version. The published study and the individual implemented workflows have defined differences, including sunglint correction, feature settings and aggregation controls.

## Read the manual

| Section | Contents |
|---|---|
| [Installation](Installation.md) | QGIS setup, dependencies and connections |
| [Quick start](Quick_Start.md) | Select inputs, process and inspect results |
| [Task-oriented guide](User_Guide.md) | Plan single-scene, multi-scene, multi-year and assessment tasks |
| [Studio](Studio.md) | Guided stages, controls, review, processing and storage |
| [Tool and parameter reference](Tools.md) | All 15 public tools and exact interface definitions |
| [Scientific methodology](Methodology.md) | Implemented steps, equations, symbols and method boundaries |
| [Outputs](Outputs.md) | Filenames, folders, contents, units and interpretation |
| [Scientific validation](Validation.md) | Reference roles, metrics, uncertainty and assessment limits |
| [Troubleshooting](Troubleshooting.md) | Symptoms, checks and corrective actions |
| [Dependencies](Dependencies.md) | Complete declared dependency registry |
| [Developer/API reference](Developer.md) | Processing entry points and implementation boundaries |
| [Scientific references](References.md) | Existing citation identifiers, DOI links and method support |

## Choose the workflow

Use Studio for a guided project with accepted period imagery/reference points, Median fusion and optional control-point correction. Use the Processing Toolbox to set individual phase parameters or run a masterflow. Single-Scene handles one scene; SpatioSpectral performs separate scene inversions then fusion; Spatiotemporal fits a shared model with year as a predictor. Data-acquisition and datum tools prepare observations; post-processing tools compare scenarios, map errors and assess coastal changes.

Select inputs with known reflectance scale, band order, CRS, vertical reference and sign. Review masks and reference coverage before modelling. Interpret prediction quality through the appropriate validation observations, metrics and scientific context.
