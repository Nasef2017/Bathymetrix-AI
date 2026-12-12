# Bathymetrix-AI v9.0 — Satellite-Derived Bathymetry & Coastal Dynamics

Developed by **Mohamed Aly Nasef**. | **QGIS 4.x** | **GPL-3.0-or-later**


Bathymetrix-AI is an open-source QGIS toolkit for Satellite-Derived Bathymetry (SDB) and coastal dynamics. It combines multispectral satellite imagery with ICESat-2 bathymetry or other reference depth measurements to estimate water depths in optically shallow areas. It supports the complete workflow, from data acquisition to independent validation.

Choose the guided **Studio** for an integrated project workflow or the **Processing Toolbox** for 15 public tools and detailed control. Both provide SDB capabilities, but their settings and processing protocols are not identical.


## User and scientific documentation

Read the [complete user manual](docs/manual/README.html), [quick start](docs/manual/Quick_Start.html), [tool and parameter reference](docs/manual/Tools.html), [scientific methodology](docs/manual/Methodology.html), and [dependency reference](docs/manual/Dependencies.html). Markdown versions are available in the same manual folder. The manual covers Studio and all 15 public Processing tools.

## Bathymetrix-AI Studio

- **Guided workflow:** Create or open a project and follow eight steps: Study area, Water clarity, Imagery & sources, Reference points, Shallow water, Processing, Control points, and Reports & validation.
- **Interactive mapping:** Use the OSM-based map to define the study area, review imagery, reference points, shallow-water masks and depth maps. Map services require internet access.
- **Water clarity:** Review monthly NOAA VIIRS Kd490 data to identify potentially suitable acquisition periods. Check imagery quality before accepting a period.
- **Multilingual interface:** English, Arabic, French, Kiswahili, Japanese, Chinese, Italian and Greek. Studio includes project storage, a processing log and offline documentation.

## Data acquisition and vertical datum

- **Satellite Imagery Downloader:** Search and download Sentinel-2 and Landsat 8/9 surface-reflectance imagery using STAC. Prepare individual scenes or temporal median composites, review water masks and quality layers, or import suitable local imagery.
- **ICESat-2 Data Downloader (ATL24):** Query and filter ICESat-2 observations through SlideRule. Review point coverage and quality or import local bathymetric measurements.
- **Vertical datum alignment:** Align ICESat-2 depths to local reference soundings and use the Tidal Datum Converter for supported vertical-datum transformations.

## Three SDB Masterflows

- **SDB Single-Scene Masterflow:** Process one satellite scene or suitable composite to produce one SDB map.
- **SDB SpatioSpectral Masterflow (Multi-Scene):** Process scenes independently, compare their SDB results and select or aggregate predictions to produce one consolidated depth map.
- **SDB Spatiotemporal Masterflow (Multi-Year):** Use spectral features and time in a global model, with year-specific refinement, to generate a series of bathymetric maps.

## Five scientific processing phases

- **Phase 01: Pre-processing & Indices:** Water segmentation, optional sunglint correction in the Toolbox, optically shallow water (OSW) filtering, boundary extraction and depth-sensitive spectral features.
- **Phase 02: In-Situ Filtering & RANSAC:** Screen noisy reference depths using RANSAC, least-squares or Huber-based filtering. Review the retained and rejected observations.
- **Phase 03: Global Auto-ML SDB Modeling:** Compare machine-learning regressors, including Random Forest, boosting, SVR and neural networks where installed. Use feature selection, model scoring, hyperparameter optimization and spatial cross-validation options.
- **Phase 04: Adaptive Spatial Refinement:** Apply optional mean-shift and spatial residual correction using suitable control points. Toolbox methods include KNN and Gaussian Process/Kriging.
- **Phase 05: Scientific Validation & Assessment:** Evaluate results using independent depth observations when supplied. Review R², RMSE, MAE, bias, wMAPE, plots and reports. Compare applicable vertical errors with IHO S-44 TVU criteria where supported.

## Additional analysis tools

- **Post-SpatioSpectral Fusion & Scenario Benchmark:** Compare existing temporal subsets and aggregation methods using common valid reference points where supported.
- **Coastal Dynamics & Sediment Transport:** Analyze multi-year bathymetric trends, seabed stability, erosion and accretion, shoreline movement and sediment-volume change. Check uncertainty and detection limits before interpreting change.
- **Spatial Error Map Generator:** Visualize spatial residuals before and after correction to identify remaining errors.

## Pause, Resume and Cancel

- **Pause:** Request a cooperative pause during supported operations in Studio and the Bathymetrix-AI Toolbox dialogs. Processing pauses at the next safe checkpoint, not necessarily immediately.
- **Resume:** Continue a paused operation in the same session. Supported Studio operations can also save completed checkpoints and offer Resume when the same project is reopened, if inputs and settings are unchanged.
- **Cancel:** Request termination of the operation. Some library calls must finish before a pause or cancellation can take effect; unfinished units may need to run again. Some read-only analyses are recomputed on Resume. Follow the Process Log and status indicators.

## Installation & Python Dependencies

Bathymetrix-AI v9.0 requires **QGIS 4.x (Qt6), using its bundled Python 3.12** and uses the Python environment included with QGIS. No separate Python installation or Python upgrade is required by design.

### First-Time Installation (Windows)

1. Download and install QGIS 4 from the [official QGIS website](https://qgis.org/download/).
2. Close QGIS.
3. Open **OSGeo4W Shell** from the Windows Start menu, using the environment associated with your QGIS 4 installation. Run `python -c "import sys; print(sys.executable)"` to confirm that Python belongs to that QGIS installation, not another Python environment.
4. Copy and run the following command to install the additional Python libraries, including optional machine-learning models and reporting packages.

```bash
python -m pip install "defusedxml>=0.7.1" pandas scipy rasterio matplotlib "scikit-learn>=1.5.0" joblib "shapely>=2.0" pyproj "sliderule>=5.4.3" pyarrow geopandas netCDF4 xgboost lightgbm catboost optuna scikit-optimize seaborn openpyxl requests urllib3 affine fiona
```

5. Check for dependency conflicts by running `python -m pip check`.
6. Open QGIS and install Bathymetrix-AI through **Plugins > Manage and Install Plugins > Install from ZIP**.
7. Go to **Plugins > Bathymetrix-AI > Check libraries** to verify that the required libraries are available and compatible.
8. Open Studio from the toolbar or choose an algorithm from the Processing Toolbox.

### Automatic Dependency Detection

Bathymetrix-AI includes a built-in dependency manager that:

- Detects missing Python libraries.
- Checks library versions and compatibility.
- Identifies import and binary compatibility errors.
- Reports the libraries required by each scientific tool.
- Provides installation commands for missing packages.

Missing optional libraries may limit specific features without preventing unrelated tools from working.

**Important:** QGIS, GDAL, NumPy and Qt are managed by the QGIS installation. Do not manually upgrade them using pip. Always use the Python environment supplied with QGIS and install only compatible package versions. Even without `--upgrade`, pip may change indirect dependencies to satisfy package requirements. If the command would replace QGIS-managed components, stop and resolve the dependency conflict first; use the library check report to install only the missing compatible packages. Restart QGIS after changes.

GitHub authentication is required for SlideRule downloads. The same existing connection is used by Studio and the ICESat-2 Toolbox tool. Local processing and imported depth points do not require GitHub sign-in. Online data and basemap services require internet access.

## Outputs and documentation

- GeoTIFF depth maps, water masks, OSW boundaries, filtered points and model diagnostics.
- Aggregated or yearly maps, spatial correction products, residual/error maps and validation reports, depending on the selected workflow.
- [Tutorial](docs/Tutorial_Guide.md) · [Studio guide](docs/Studio_Guide.md) · [Scientific workflow](docs/Studio_Scientific_Protocol.md) · [Studio/Toolbox differences](docs/Protocol_Differences.md)
- [Outputs](Outputs_Description.md) · [Compatibility](docs/Compatibility.md) · [Validation and limitations](docs/Validation_and_Limitations.md).

## Key references

1. [Nasef, M. A.; Poursanidis, D.; Alevizos, E.; Soliman, A. (2026). Multi-Temporal Sentinel-2/ICESat-2 Bathymetry Using Post-Inversion Aggregation and Spatial Residual Correction. Remote Sensing, 18(23), 4182.](https://doi.org/10.3390/rs18234182) — Temporal subset selection, post-inversion aggregation and spatial correction.
2. [Nasef, M. A. Bathymetrix-AI v9.0.](https://github.com/Nasef2017/Bathymetrix-AI) — Software; cite the exact version used.
3. [Magruder et al. (2026). ICESat-2 ATL24 Version 3 ATBD.](https://doi.org/10.5067/IGJIEYRO2NEX) — ATL24 bathymetry product.
4. [Parrish et al. (2025). Analysis and accuracy assessment of a new global nearshore ICESat-2 bathymetric data product.](https://doi.org/10.1029/2025EA004391) — ATL24 accuracy background.
5. [Shean et al. (2023). SlideRule.](https://doi.org/10.21105/joss.04982) — ICESat-2 data access.
6. [Stumpf et al. (2003). Determination of water depth with high-resolution satellite imagery.](https://doi.org/10.4319/lo.2003.48.1_part_2.0547) — Spectral log-ratio bathymetry.
7. [Hedley et al. (2005). Simple and robust removal of sun glint.](https://doi.org/10.1080/01431160500034086) — Toolbox sunglint correction.
8. [Fischler & Bolles (1981). Random Sample Consensus.](https://doi.org/10.1145/358669.358692) — Robust filtering.
9. [Alevizos (2020). A combined machine learning and residual analysis approach for improved retrieval of shallow bathymetry.](https://doi.org/10.3390/rs12213489) — Spatial residual correction.
10. [Roberts et al. (2017). Cross-validation strategies for structured data.](https://doi.org/10.1111/ecog.02881) — Spatial validation.
11. [Wheaton et al. (2010). Accounting for uncertainty in DEMs from repeat topographic surveys.](https://doi.org/10.1002/esp.1886) — Change detection and uncertainty.
12. [IHO (2024). Satellite-Derived Bathymetry Best Practice Guide (B-13).](https://iho.int/uploads/user/pubs/bathy/B_13_Ed100_032024.pdf) — SDB practice and limitations.

See [full references](docs/Key_References.md), [BibTeX](docs/Key_References.bib) and [How to cite](docs/How_to_Cite.md).

## Scientific use and support

SDB estimates depend on water clarity, depth, seabed reflectance and reference data quality. Keep training, control and independent validation points separate. IHO S-44 vertical-error comparisons are not survey certification. Do not use unvalidated SDB for navigation.

Studio uses its own sensor-specific feature recipe and median fusion; sunglint correction is disabled in Studio. The Toolbox offers alternative settings. The published study is a methodological reference, not a claim that every default workflow reproduces its results.

**Release verification:** package and Python syntax have been checked outside QGIS. Full execution on QGIS 4, including Pause/Resume, remains to be tested.

[Official repository](https://github.com/Nasef2017/Bathymetrix-AI) · [Report an issue](https://github.com/Nasef2017/Bathymetrix-AI/issues) · [License](LICENSE) · [Notice](NOTICE).

### 🤖 AI Acknowledgment

The development of the Bathymetrix-AI code, its logical structure, user interface, and technical documentation was significantly enhanced and optimized with the assistance of **Google Gemini (Google)** and **ChatGPT (OpenAI)**. These AI tools assisted in debugging complex workflows, improving software architecture, and applying best practices in software engineering and data science.

## Security hardening and native Studio

This public v9.0 package runs independently of any external desktop application bundle. Studio uses `BATHYMETRIX_STUDIO_ROOT`, `BATHYMETRIX_STUDIO_CACHE` or its QGIS storage preferences. The default workspace is `~/Documents/Bathymetrix-AI_Studio`; no legacy application installation or directory is searched.

Install `defusedxml>=0.7.1` in the same QGIS Python environment for safe satellite XML metadata parsing. Close QGIS before installing libraries. The dependency checker and Studio startup check include this parser.

Pause/Resume/Cancel remain cooperative. Data checkpoints use bounded JSON/NumPy archives with object deserialization disabled. Old `.pkl` checkpoints are never loaded; unsupported fitted models are recomputed after restart, so Resume can take longer. Same-session Pause/Resume retains the running calculation. Exported model filenames and formats remain unchanged for scientific interoperability; this plugin never automatically loads those pickle/joblib exports. Checksums detect corruption but do not establish who produced a file.

See [Security and migration](docs/Security_and_Migration.md) and [Security audit](docs/Security_Audit.md) for the trust boundaries, retained legacy data readers, scan findings and runtime test limitations.

## Project folder organization

New Studio projects use `00_Materials`, five project-level `Phase_01` through `Phase_05` folders, and `99_Cache`. Each phase contains its own scene folders; scene dates and ordinals are generated from the actual selected periods. Water clarity is in Phase 01; monthly models and the combined map are in Phase 03; correction and validation are Phase 04 and Phase 05. Scientific filenames and calculations are unchanged.

Existing projects retain their original paths and open without an automatic move or conversion. Keep the new `project_layout.json` with new projects. See [Output layout](docs/Output_Layout.md) and [Latest change and verification report](docs/Layout_Change_Report.md).
