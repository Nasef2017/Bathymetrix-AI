<table>
<tr>
<td>

<img src="icon.png" width="100">

</td>
<td>

**Bathymetrix-AI v8.2: Advanced SDB Toolkit & Coastal Dynamics**

</td>
</tr>
</table>


> **Note:** Bathymetrix-AI v8.2 supports any satellite imagery provided that the imagery is atmospherically corrected (Surface Reflectance) and the raster values are stored as Float.

**Bathymetrix-AI (v8.2)** is a professional QGIS research toolkit for Satellite-Derived Bathymetry (SDB) and accuracy assessment.

The toolkit integrates multispectral satellite imagery with ICESat-2 (ATL24) LiDAR bathymetry through a modular and adaptive Machine Learning framework. It is designed to automate the main SDB processing steps while maintaining control over data quality, model selection, spatial refinement, uncertainty, and scientific validation.

At the core of Bathymetrix-AI is the **SDB Single Masterflow** — the standard end-to-end workflow for producing a bathymetric map from a single satellite scene.

The toolkit also provides advanced Masterflows and standalone modules for more complex situations, including:
- **SDB SpatioSpectral Masterflow** — for evaluating and combining multiple satellite scenes of the same area.
- **SDB SpatioTemporal Masterflow** — for multi-year SDB modeling using time as part of the learning process.
- **Coastal Dynamics Analysis** — for analyzing bathymetric change, seabed stability, erosion, accretion, and shoreline dynamics.
- **ICESat-2 Downloader** — for acquiring and preparing ICESat-2 bathymetry data.
- **Tidal Datum Converter** — for converting bathymetric observations between tidal reference systems.


## v8.0 — STAC Satellite Imagery Downloader

The previously introduced Satellite Imagery Downloader is documented for Sentinel-2A Level-2A and Landsat 8/9 Collection 2 Level-2 reflectance acquisition through Element 84 Earth Search. It supports ROI/date/cloud selection, single-scene downloading, temporal median composites, water-only masking, Float32 reflectance, quality rasters and directory-only destinations. See [technical documentation](docs/Sentinel2_Downloader_Technical_Documentation.md) and [v8.0 changelog](CHANGELOG.md).

Sentinel-2A Level-2A has 12 reflectance bands (B10 excluded); Landsat 8/9 Level-2 has seven optical SR bands. Apply source asset scale/offset and protect nodata before conversion. Data and method citations are listed in the technical guide.

---

### 🌟 Key Capabilities & Innovations

* 🛡️ **Physics-Driven Feature Engineering (Physics-Based Attenuation Linearization):**
  * Linearizes optical exponential attenuation according to the Beer-Lambert law ($L(\lambda) = L_\infty + C_b \cdot e^{-2K z}$) via Log-transformed spectral bands ($\ln(10000 \cdot R + 1)$), with a reported near-zero systematic depth bias ($+0.0157\text{ m}$) in the documented example and reducing the potential impact of systematic bias on volumetric estimates.
* 🌊 **Advanced Multi-Method Optically Shallow Water (OSW) Engine:**
  * Features physics-based automated extinction detection (**Automated Knee-Point Extinction [Recommended]**, **Turbidity-Invariant Log-Ratio Extinction**, **Multi-Otsu / GMM 3D Spectral Clustering**, and **Connected-Component Topological Cleaning**) to strictly isolate shallow coastal zones from deep ocean and plume interference.
* 🎯 **Robust Model Selection & Winner Stability Simulation:**
  * Evaluates 15+ machine learning algorithms across **7 specialized selection strategies**, including **Monte Carlo Winner Stability** (testing candidate models across $N$ stochastic noise iterations) and auto-balanced multi-metric weighting.
* 🔄 **Decoupled Adaptive Spatial Refinement & IHO S-44 Assessment:**
  * Features independent, decoupled controls for **Depth Variance Correction (Datum Mean Shift)** and **Spatial Residual Error Modeling (Standard/Robust KNN, Gaussian Process / Kriging)**, generating uncertainty maps and evaluating results against **IHO S-44 Order 1a/2 Total Vertical Uncertainty (TVU)** standards with interactive HTML dashboards.
* 🏔️ **Interactive 3D Seabed Modeling & Scaled Metric Dimension Bars:**
  * Generates high-definition 3D Seabed Topography and Bathymetry models with dynamic deep-to-shallow camera alignment, balanced vertical exaggeration, baseline depth contours, and calibrated metric dimension scale bars (km / m axes) directly inside validation reports and dashboards.
* ⏱️ **Robust SpatioTemporal AI Modeling:**
  * Incorporates time/year directly into a Global Spatiotemporal AI model, with intelligent data validation that gracefully skips point-deficient years without workflow interruption while training and predicting across all valid temporal scenes.
* 🌐 **Automated Hydrodynamic Tidal Datum Engine:**
  * Integrated **NASA GSFC GOT4.10c** global ocean tide model for automated constituent caching and seamless vertical datum transformations ($WGS84 \leftrightarrow MSL \leftrightarrow LAT \leftrightarrow CD$).
* 🏖️ **Comprehensive Coastal Dynamics & Volumetric Tracking:**
  * Multi-year morphological analysis including Net Bathymetric Change, Morphological Stability Index (MSI), Statistical Level of Detection (StatCD), shoreline migration, and Target ROI volumetric sand tracking ($m^3$).

---

### 🔬 Scientific Methodology — Core 5-Phase Workflow

The **SDB Single Masterflow** provides the core processing architecture of Bathymetrix-AI.
It organizes the complete SDB process into five connected phases:

**Phase 01 → Phase 02 → Phase 03 → Phase 04 → Phase 05**

Each phase has a specific role, from preparing the satellite data and cleaning the training observations to building the AI model, refining the spatial prediction, and scientifically validating the final result.



#### Phase 01: Advanced Pre-processing
The first phase prepares the satellite imagery for bathymetric modeling by isolating the aquatic domain, reducing radiometric interference, and generating depth-sensitive spectral features.
- **Sun-Glint Removal:** Reduces surface reflection effects to improve the visibility of the seabed signal using the Hedley approach (Hedley et al., 2005). The implementation also handles infinite and NaN values to improve processing stability.
- **Water Segmentation:** Identifies the aquatic domain using NDWI, MNDWI, and NWI together with adaptive thresholding, supporting both automated masking and seamless Ready-made Water Mask polygon ingestion.
- **Deep Water OSW Filtering:** Removes deep-water areas that are unsuitable for optically derived bathymetry using the new multi-method engine (Automated Knee-Point Extinction, Turbidity-Invariant Log-Ratio Extinction, Multi-Otsu/GMM 3D Spectral Clustering, and Connected-Component Topological cleaning).
- **OSW Boundary Extraction:** Automatically generates the Optically Shallow Water boundary as a GeoPackage vector while preserving the CRS of the source imagery.
- **Log-Ratio Features & Indices:** Transforms spectral information into bathymetry-sensitive features based on light attenuation principles. This includes physics-based Log-Ratio features such as Blue/Green, together with additional spectral indices.

#### Phase 02: Robust Filtering
This phase focuses on improving the quality of the training dataset before machine-learning modeling.
The workflow identifies unreliable observations, outliers, and environmental noise in the depth measurements.
- **Noise Removal & Bypass:** Iteratively identifies high-confidence depth observations using Linear RANSAC, LS Variance Fit, or Huber Variance Fit. When disabled by the user, the input training dataset passes directly and untouched into Phase 03.
- **Dynamic Diagnostic Plotting:** Generates readable diagnostic plots using robust percentile-based visualization so that extreme noise does not dominate the displayed variance and trend patterns.

*The objective of Phase 02 is simple: Better training data → More reliable AI modeling.*

#### Phase 03: Global Auto-ML & Feature Analysis
This is the main machine-learning stage of the workflow.
Instead of relying on a single predefined algorithm, Bathymetrix-AI automatically evaluates multiple models and determines which approach is most suitable for the available dataset.
- **Feature Analysis:** Identifies weak, redundant, or highly correlated features using Pearson correlation, Spearman correlation, and automated selection approaches such as Automatic-RANSAC and Automatic-Random Forest.
- **Algorithm Benchmarking:** Evaluates more than 15 machine-learning algorithms, including models such as Random Forest, Gradient Boosting, XGBoost, CatBoost, SVR, MLP, and other supported regressors.
- **Model Selection & Winner Stability:** Evaluates models using 7 distinct selection strategies (Winner Stability via Monte Carlo Sensitivity Simulation, SDB Composite Score, Max R², Min RMSE, Min wMAPE, Min |Bias|, Min MAE) with auto-balanced metric weighting and custom syntax parsing.
- **Hyperparameter Optimization:** Automatically searches for suitable model parameters using Random Search, Grid Search, or Bayesian Optimization.
- **Spatial Cross-Validation:** Provides spatial block cross-validation to evaluate model performance while reducing the risk of overly optimistic results caused by spatial dependence.
- **Ensemble Blending:** Supports multiple prediction-combination strategies, including Standard Average, Median, Stacking, and **Uncertainty-Weighted Pixel Fusion**. The Uncertainty-Weighted approach gives greater influence to predictions with lower estimated residual uncertainty.
- **Memory-Efficient Prediction:** Large rasters are processed in chunks to reduce memory usage and reduce the risk of memory-related failures during prediction.
- **Customization:** Advanced users can control model parameters and optimization settings for detailed experimentation and research.

*The output of Phase 03 is the initial global bathymetric prediction.*

#### Phase 04: Adaptive Refinement (Decoupled Architecture)
Global machine-learning models can perform well overall while still missing small-scale spatial patterns. Phase 04 is designed to address these remaining local errors with completely independent, decoupled controls.
- **Depth Variance Correction (Datum Mean Shift):** Calibrates and corrects global systematic datum offsets against adaptive control points.
- **Spatial Residual Modeling:** Analyzes local prediction errors and generates 2D spatial residual correction grids using Standard KNN, Robust KNN (Huber Weights), or Gaussian Process / Kriging.
- **Adaptive Re-training & Pixel Fusion:** Combines model information, Phase 03 depth maps, and spatial error grids to generate a refined bathymetric surface.
- **IHO Standards Assessment:** Evaluates results against applicable IHO Order 1a/2 Total Vertical Uncertainty (TVU) standards.

*The main purpose of Phase 04 is: Global prediction → Local error analysis → Spatial refinement → Improved final SDB.*

#### Phase 05: Validation & Reporting
The final phase evaluates the complete SDB result using independent validation information when available.
- **Independent Accuracy Assessment:** The final model can be tested against unseen validation points to provide an independent assessment of predictive performance. Typical metrics include **R²** (Coefficient of Determination), **RMSE** (Root Mean Square Error), and **wMAPE** (Weighted Mean Absolute Percentage Error). The workflow can also assess results against relevant IHO Order 1a/2 TVU criteria.
- **Interactive Validation Dashboard:** The system generates a structured HTML dashboard containing model leaderboards, validation metrics, diagnostic plots, 3D seabed visualizations with dimension bars, and summary information.

*The final objective is not only to generate a depth map, but also to provide a measurable and traceable assessment of its quality.*

---

### From Core Workflow to Advanced Analysis
The SDB Single Masterflow is the foundation of the Bathymetrix-AI processing architecture.
When the project becomes more complex, the toolkit provides additional workflows designed for specific objectives:
- **One satellite scene** → SDB Single Masterflow
- **Multiple scenes of the same area** → SDB SpatioSpectral Masterflow
- **Multiple years** → SDB SpatioTemporal Masterflow
- **Yearly SDB maps** → Coastal Dynamics Analysis

This structure allows Bathymetrix-AI to progress from single-scene bathymetric mapping to multi-scene optimization, and finally to multi-year bathymetric and coastal change analysis.

The detailed descriptions of these advanced Masterflows and standalone modules are provided in the sections below.

🚀 **Masterflows & Standalone Modules**

### 1️⃣ SDB Single Masterflow
What if you could turn a satellite image into a bathymetric map without manually choosing algorithms, tuning dozens of parameters, or building the workflow step by step? That is the idea behind the **SDB Single Masterflow**.

I designed the Single Masterflow as a complete end-to-end workflow for **Satellite-Derived Bathymetry (SDB)** from a single satellite scene. Instead of running separate tools one by one, the Masterflow organizes the complete process into a single workflow:
**Pre-processing → Data Filtering → AI Modeling → Adaptive Refinement → Scientific Validation**

<p align="center">
  <img src="SDB Single MasterFlow.drawio.png" width="80%">
</p>

#### What does it actually do?
- First, the satellite image is prepared for SDB. The workflow performs the required preprocessing, including atmospheric and water-related preparation, sun-glint correction, water masking, and spectral feature extraction.
- Then, the training data are examined and filtered to reduce the influence of unreliable or abnormal observations.
- After that comes the AI modeling stage. The workflow can evaluate multiple machine-learning algorithms and identify the model that performs best for the available dataset.
- But the process does not stop at producing a raw prediction. The resulting SDB is passed through an **Adaptive Refinement** stage, where spatial residual patterns can be analyzed and corrected to improve the final bathymetric surface.
- Finally, when independent validation data are available, the workflow evaluates the result using scientific performance metrics.

#### Why is this useful?
Traditional SDB processing can become a long chain of separate steps:
`Satellite image → preprocessing → masking → feature extraction → filtering → model training → prediction → correction → validation...`

For many users, the challenge is knowing **how they should be connected and how to keep the workflow consistent**. The Single Masterflow is designed to solve that problem. It provides a structured workflow where the processing stages are connected and executed as one complete SDB pipeline.

#### When should you use it?
The Single Masterflow is the right choice when you have:
- 📡 **One suitable satellite scene**
- 📍 **Training depth data**
- 🎯 **Optional independent validation data**

and your goal is to produce **one reliable SDB map for that scene**.

It is especially useful for standard SDB production, testing machine-learning models, processing a specific acquisition date, and establishing a consistent SDB workflow. Think of it as the **foundation of the Bathymetrix-AI Masterflows**.

---

### 2️⃣ SDB SpatioSpectral Masterflow
What if the problem is not your SDB model — but simply choosing the wrong satellite scene? A satellite image may look visually good, but that does not necessarily mean it will produce the best bathymetric result. Water clarity, sun-glint, waves, turbidity, atmospheric conditions, and other factors can strongly affect SDB performance.

That is why I developed the **SDB SpatioSpectral Masterflow**. Instead of asking the user: *“Which satellite image should I use?”*, the workflow asks: *“What can each available scene tell us about the bathymetry?”*

<p align="center">
  <img src="SDB SpatioSpectral Masterflow.drawio.png" width="80%">
</p>

#### How does it work?
The workflow starts with multiple satellite scenes covering the same area (e.g., Scene 1 + Scene 2 + Scene 3 + Scene 4). Each scene is processed **independently**.
- **Phase 1 (Pre-processing) & Phase 2 (Data Filtering)** are applied to each scene. The training data are evaluated for that specific scene, which is important because the same training point may behave differently from one image to another.
- **Phase 3 (AI Modeling)** models each scene independently using the available machine-learning algorithms. The result is a separate SDB map for each scene, together with its model performance and reliability information.

**Then comes the important part.** The system does **not simply merge all images together**. Instead, it compares the independent SDB results and allows different strategies to determine the most appropriate final representation:
- 🏆 **Select Best Scene:** Automatically choose the scene with the strongest model performance.
- 📊 **Weighted Mean:** Give stronger influence to scenes that produced more reliable results.
- 📐 **Weighted Median:** Use scene reliability while keeping the result more resistant to unusual or extreme predictions.
- 📈 **Median & Mean:** Use standard aggregations without assigning additional weights.

This means the workflow uses the **actual SDB performance of each scene** to help determine how the final bathymetry should be represented. Cloud percentage alone does not tell the whole story.

After aggregation, the resulting bathymetric map moves to **Phase 4 (Adaptive Refinement)** where remaining local spatial residual errors can be corrected. Finally, **Phase 5 (Scientific Validation)** evaluates the aggregated result and generates the same extensive **Interactive HTML Dashboards and detailed reports** as the Single Masterflow, including an assessment against applicable **IHO S-44 TVU criteria**.

#### When should you use it?
Use it when:
- 📡 You have **multiple satellite scenes of the same area**
- ❓ You are **not sure which scene is best**
- 🤖 You want the system to **evaluate the scenes automatically**
- 🗺️ You want **one final bathymetric map** from multiple observations (for a single time period).

---

### 3️⃣ SDB SpatioTemporal Masterflow
What if an SDB map could do more than show the seabed — what if it could help explain how the seabed changes over time? While the Single Masterflow focuses on one satellite scene, and the SpatioSpectral Masterflow works with multiple scenes to produce one improved SDB map, the SpatioTemporal Masterflow is designed for a different question:

**How does bathymetry evolve through time?**

<p align="center">
  <img src="SDB SpatioTemporal Masterflow.drawio.png" width="80%">
</p>

#### How does it work?
Imagine having satellite imagery from 2019, 2021, 2023, and 2025. The goal is not simply to create four independent SDB maps. Instead, the workflow uses the information from all available years to build a **Global Spatiotemporal AI Model**.

For each year, the imagery is first processed independently through preprocessing and data filtering. Then the training information from the different years is combined into a global matrix containing: **Spectral Features + Depth + Year**.

The important difference is that **Year becomes a feature inside the AI model**. This allows the model to learn from the relationship between spectral information, depth, and time, rather than treating every year as a completely isolated problem. The global model can then generate consistent maps for each year (SDB 2019, 2021, 2023, 2025). 

After that, Adaptive Refinement is performed separately for each year to address local spatial errors that may differ from one year to another. The result is a **consistent series of bathymetric maps through time**.

#### Coastal Dynamics Analysis (Module 06)
The yearly SDB maps become the input for the **Coastal Dynamics Analysis** tool. Instead of looking at each map separately, the tool analyzes the changes between years. It investigates:
- **Long-term bathymetric trends & Net bathymetric change**
- **Morphological Stability Index (MSI)** (computes the volatility and stability of the seabed based on temporal depth variance).
- **Erosion and accretion & Shoreline movement**
- **Volumetric Sand Tracking & Target ROI Analytics:** Utilizes robust Linear Regression to track sediment volume (m³).

The system can also apply a dynamic noise threshold (Statistical Level of Detection - StatCD) so that very small apparent changes are not automatically interpreted as real seabed change.

#### Why is this important?
A single SDB map tells us: *"What is the seabed like?"*
Multiple SDB maps tell us: *"How has the seabed changed?"*

This creates a complete chain from satellite observations to temporal coastal interpretation:
**Multiple Years → Global Spatiotemporal AI → Yearly SDB Maps → Temporal Bathymetric Analysis → Morphological & Coastal Dynamics**

---

### 🛠️ Other Standalone Tools

**ICESat-2 Downloader**
A specialized standalone tool to query, filter, and download ICESat-2 (ATL24, ATL03, ATL06) LiDAR data through **SlideRule Earth (NASA Earthdata / NSIDC)** for integration into the MasterFlow pipeline.

> **Authentication Notice:** Downloading ICESat-2 ATL24 data through SlideRule Earth (NASA Earthdata / NSIDC) requires GitHub authentication. All other Bathymetrix-AI processing tools remain accessible without authentication.
> The downloader integrates official SlideRule Earth GitHub Device Flow authentication (`https://login.slideruleearth.io`) directly in QGIS — no manual PAT creation is required for standard users (optional PAT with `read:org` scope is also supported for advanced or headless workflows). See [SlideRule Authentication Guide](docs/SlideRule_Authentication_Guide.md).

**Tidal Datum Converter**
A dedicated standalone tool to seamlessly convert and correct bathymetric data across different tidal datums (e.g., Mean Sea Level to Chart Datum) integrating the NASA GSFC GOT4.10c automated global ocean tide model, ensuring accurate vertical alignment for precise charting and temporal comparisons.

### 📊 Performance Metrics

The tool evaluates results using three main standards:  
**R²** (Coefficient of Determination): Measures how well the model fits the data.  
**RMSE** (Root Mean Square Error): Measures the root mean square of vertical errors in meters.  
**wMAPE** (Weighted Mean Absolute Percentage Error): Measures the relative error across different depth ranges.

### 🛠️ Installation & Dependencies  
Use the Python environment supplied with your QGIS installation (on Windows, the **OSGeo4W Shell** or `python-qgis.bat`). The plugin classifies dependencies into **Core**, **Algorithm-Specific**, and **Optional** tiers via `infrastructure/dependency_manager.py`:

- Missing **algorithm-specific** dependencies affect only the algorithms that use them and do not block QGIS startup or unrelated workflows.
- `icepyx` is **not used and not required** by Bathymetrix-AI v8.2.
- `qgis` / `qgis.PyQt` and `osgeo` (GDAL Python bindings) are supplied by QGIS itself; never install standalone `PyQt5` or `PyQt6`, and avoid blind `pip install --upgrade` commands on QGIS-managed NumPy or GDAL binary libraries.

Install only missing or incompatible algorithm packages into your QGIS Python environment:

```bash
python -m pip install numpy pandas "scikit-learn>=1.5.0" scipy joblib rasterio matplotlib "shapely>=2.0" pyproj "sliderule>=5.4.3" pyarrow geopandas netCDF4 scikit-optimize optuna xgboost lightgbm catboost
```

For supplementary Excel (`.xlsx`) reports and `seaborn` styling, install optional dependencies:

```bash
python -m pip install openpyxl seaborn
```

| Category | Distribution | Import Name | Purpose / Notes |
|---|---|---|---|
| **Core** | QGIS (`qgis`, `qgis.PyQt`) | `qgis.core` | Provided by QGIS runtime; verified at startup for plugin initialization and Processing registration. |
| **Algorithm-Specific (QGIS)** | `GDAL` | `osgeo.gdal` | Provided by QGIS/OSGeo4W; required by Phase 01, Masterflows, Coastal Dynamics, and 4.1 Fusion (`gdal:*` tools). Do not install via pip. |
| **Algorithm-Specific** | `numpy`, `pandas`, `scipy`, `rasterio`, `matplotlib` | `numpy`, `pandas`, `scipy`, `rasterio`, `matplotlib` | Core numerical arrays, tabular metrics, interpolation, GeoTIFF I/O and plots. |
| **Algorithm-Specific** | `scikit-learn>=1.5.0`, `joblib`, `scikit-optimize`, `optuna`, `xgboost`, `lightgbm`, `catboost` | `sklearn`, `joblib`, `skopt`, `optuna`, `xgboost`, `lightgbm`, `catboost` | Machine learning training/optimization. Missing optional boosters (`xgboost`/`lightgbm`/`catboost`/`optuna`/`skopt`) disable only those learners and are recorded with exclusion reasons, active regressors, optimizer engine, and library versions in `3_ML_Reproducibility_Metadata.json` / `4_ML_Reproducibility_Metadata.json`. |
| **Algorithm-Specific** | `shapely>=2.0`, `pyproj` | `shapely`, `pyproj` | Geometry WKB decoding (`shapely.from_wkb` requires Shapely 2.x) and CRS transforms (Sentinel-2 / ICESat-2). |
| **Algorithm-Specific** | `sliderule>=5.4.3`, `pyarrow`, `geopandas` | `sliderule`, `pyarrow`, `geopandas` | ICESat-2 ATL24/ATL03/ATL06 SlideRule downloader and GeoParquet responses (`geopandas` is required at runtime by `sliderule`). Minimum supported: `>=5.4.3`; individually tested: `5.4.3`, `5.8.1`, `5.9.1`. |
| **Algorithm-Specific** | `netCDF4` | `netCDF4` | Tidal Datum Converter constituent grids (GOT4.10c / FES2014). |
| **Optional** | `seaborn`, `openpyxl` | `seaborn`, `openpyxl` | `seaborn` enhances validation figures (`matplotlib` fallback remains); `openpyxl` enables `.xlsx` exports in SDB-08 / SDB-12 (`.csv` remains available without it). |

Plugin startup runs a lightweight validation check that verifies `Core` imports (`AVAILABLE`) and checks metadata/version specs on algorithm-specific and optional libraries (`NOT_TESTED` until actual import/API checks run before algorithm execution) without blocking initialization or changing the Matplotlib backend. Diagnostic instructions resolve the active QGIS Python interpreter automatically. You can run a full import, version, and binary/API diagnostic check from the QGIS Python Console via `SdbToolsPlugin.get_dependency_report()` (or `infrastructure.dependency_manager`). After installing packages, run `python -m pip check` and restart QGIS.

## 🔐 Privacy & Security

Bathymetrix-AI runs its SDB modeling, spatial refinement and validation workflows within QGIS. The data-acquisition tools contact the external services listed below when requested by the user.

- **GitHub sign-in:** Device Flow opens GitHub in the user's web browser. Bathymetrix-AI does not request the GitHub password or two-factor authentication codes. The optional PAT is exchanged with SlideRule Earth over HTTPS for a temporary SlideRule session token.
- **Session storage:** With secure persistence enabled, the session is stored through QGIS Authentication Manager or, on Windows, Windows Credential Manager when available. Otherwise, the session is kept in memory. Disconnecting clears locally stored session credentials; remote GitHub authorization can be managed separately in [GitHub settings](https://github.com/settings/applications).
- **Data sharing:** Downloader requests send the selected area of interest and relevant query parameters (such as dates and filters) to the relevant external service. Generated outputs, logs and reports may contain project paths, geographic information and processing details; review them before sharing.
- **Credential handling:** Do not include real PATs or session tokens in scripts, project files, screenshots, logs or shared archives. For headless SlideRule authentication, use the `SLIDERULE_GITHUB_TOKEN` environment variable rather than embedding a token in source code.

## 🌐 External Services

| Service | Purpose |
|---|---|
| [Element 84 Earth Search](https://earth-search.aws.element84.com/v1) | STAC imagery search for Sentinel-2A and Landsat-8/9. |
| AWS Open Data and [Microsoft Planetary Computer](https://planetarycomputer.microsoft.com/) | Access to satellite imagery assets; the Landsat public HTTPS workflow obtains a temporary public SAS token automatically. |
| [SlideRule Earth](https://slideruleearth.io/) and [SlideRule Authenticator](https://login.slideruleearth.io) | ICESat-2 queries and session authentication; underlying ICESat-2 products originate from NASA Earthdata / NSIDC. |
| [GitHub](https://github.com/) | User authorization for SlideRule Device Flow or optional PAT authentication. |
| NASA GSFC | Automatic download of the GOT4.10c tide model when needed; cached files can be reused. |
| Tailwind CSS and Plotly CDNs | External resources used by generated HTML dashboards when opened in a browser; some interactive or styling features may require internet access. |

## 🔑 Authentication Requirements

- **ICESat-2 Data Downloader (2.2):** SlideRule access requires GitHub authentication. Device Flow is the recommended method for interactive use; a PAT is optional for advanced or headless workflows. See the [SlideRule Authentication Guide](docs/SlideRule_Authentication_Guide.md).
- **Satellite Imagery Downloader (2.1):** The default public HTTPS workflow does not require a user account or cloud credentials. The existing AWS S3 fallback may use credentials already configured by the user.
- **Other processing tools:** No SlideRule or GitHub sign-in is required. Tools that download external data still require network access when the data are not already available locally.

## 🖥️ Supported Platforms

The plugin metadata declares QGIS `3.22` through `4.99`. The UI and authentication layers use `qgis.PyQt` with Qt5/Qt6 (`QAction`, dialog `exec`, Qt/QGIS enum) compatibility shims; secure credential storage uses the QGIS Authentication Manager across platforms, with an additional Windows Credential Manager option.

- **Verified runtime environment:** **QGIS 4.0.2 (`Python 3.12.13`, `Qt 6.11.0`, `GDAL 3.12.4`) on Windows**, with SlideRule Python client compatibility individually tested on **`5.4.3`** (in QGIS 4.0.2), **`5.8.1`** (isolated Python 3.12), and **`5.9.1`** (isolated Python 3.12), minimum supported **`>=5.4.3`**.
- **Declared but untested environments:** QGIS `3.22` – `3.x` (Qt5) and macOS/Linux remain declared in `metadata.txt` using compatibility shims, but were not executed during this release audit and should be validated prior to production deployment.

## 🔬 Scientific Limitations

- Optical SDB depends on water clarity, depth, seabed reflectance, atmospheric correction, acquisition conditions and the coverage and quality of reference observations. Predictions outside the optically shallow domain or training support may be unreliable.
- Spatial refinement and estimated uncertainty depend on the reference data and correction method. Use representative, independent validation observations where possible; spatial cross-validation and local control do not automatically establish transferability to other sites or dates.
- Multi-scene and multi-year comparisons require consistent vertical references, spatial grids and valid coverage. Apparent morphological changes may include measurement and modeling errors; interpret changes relative to their uncertainty.
- Assessment against IHO S-44 Order 1a/2 TVU criteria is a vertical-accuracy comparison, not certification of full hydrographic survey compliance or suitability for navigation. Independent hydrographic verification is required for safety-critical applications.

---

### 📧 Contact & Citations

**Author:** Mohamed Aly Nasef  
**Email:** Eng.m.nasef2017@gmail.com, Nasefm.aly@alexu.edu.eg  

**Recommended ICESat-2 ATL24 (Version 03) Dataset Citation:**
- Magruder, L. A., Parrish, C. E., Perry, J., Swinski, J. P., Holwill, M., To, A., & Kief, K. (2026). *ATLAS/ICESat-2 L3A Along Track Coastal and Nearshore Bathymetry, Version 3* [Data set]. Boulder, Colorado USA. NASA National Snow and Ice Data Center Distributed Active Archive Center. https://doi.org/10.5067/ATLAS/ATL24.003

**Key References:**
- **ATL24 Algorithm Theoretical Basis Document (ATBD):** Magruder, L., Parrish, C., Perry, J., Swinski, J. P., Holwill, M., Kief, K., & Corcoran, F. *Ice, Cloud and Land Elevation Satellite-2 (ICESat-2) Project Algorithm Theoretical Basis Document (ATBD) for Coastal and Nearshore Along-Track Bathymetry Product (ATL24)*. NASA NSIDC. https://doi.org/10.5067/PXJMCZD0MYLN
- **ATL24 Algorithm Development:** Magruder, L. A., Parrish, C. E., Perry, J., Holwill, M., Swinski, J. P., & Kief, K. *ICESat-2 Coastal and Nearshore Bathymetry Product Algorithm Development*. *Earth and Space Science*. https://doi.org/10.1029/2025EA004390
- **ATL24 Global Accuracy Assessment:** Parrish, C. E., Magruder, L. A., Perry, J., Holwill, M., Swinski, J. P., & Kief, K. *Analysis and Accuracy Assessment of a New Global Nearshore ICESat-2 Bathymetric Data Product*. *Earth and Space Science*. https://doi.org/10.1029/2025EA004391
- **SlideRule Earth Platform:** Shean, D., Swinski, J. P., Smith, B., Sutterley, T., Henderson, S., Ugarte, C., Lidwa, E., & Neumann, T. (2023). SlideRule: Enabling rapid, scalable, open science for the NASA ICESat-2 mission and beyond. *Journal of Open Source Software*, 8(81), 4982. https://doi.org/10.21105/joss.04982


### 🤖 AI Acknowledgment  
The development of the Bathymetrix-AI code, its logical structure, and the technical documentation were significantly enhanced and optimized using Google Gemini. The AI assisted in debugging complex workflows and ensuring the implementation follows best practices in data science.
