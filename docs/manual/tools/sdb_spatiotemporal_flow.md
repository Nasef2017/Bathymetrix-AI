# 1.3 SDB Spatiotemporal Masterflow (Multi-Year)

`sdb_tools:sdb_spatiotemporal_flow` · 1. End-to-End Masterflows

## Purpose and appropriate use

Fit a shared multi-year predictor including year, then generate yearly bathymetric surfaces. Use for consistent multi-year datasets with a clear reference-data/year relationship.

## Data contract

Required image root organized by four-digit years, output master folder and suitable calibration points. FIELD_YEAR_ICESAT links shared observations to years; per-year training/control/validation files can be discovered by filename conventions. Defaults for target fields include Field_3, so select actual fields explicitly. All years need compatible feature structure and vertical reference.

Required/optional status below is the QGIS definition. Operational conditions in the interaction section take precedence when enabling a branch. Unknown scale, datum or CRS must be resolved from source metadata; the code cannot reconstruct missing provenance.

## Exact parameters

| Name | Interface description | Type | Default | Optional / advanced | Bounds or options / parent |
|---|---|---|---|---|---|
| INPUT_IMAGE_ROOT | 📁 [0.1] Spatiotemporal Input Workspace (Contains Year Folders) | file | unset (None) | no | All files (*.*) |
| OUTPUT_MASTER_FOLDER | 📁 [0.3] Spatiotemporal Master Output Workspace | folderDestination | unset (None) | no | No explicit additional constraint exposed |
| ENABLE_PREPROCESSING | ━━━━━━━━━ ⚙️ [1] Phase 01: Pre-processing & Feature Extraction ━━━━━━━━━ | boolean | true | no | No explicit additional constraint exposed |
| COASTAL_BAND | 📡 [1.1] Coastal Band | band | 1 | no | No explicit additional constraint exposed |
| BLUE_BAND | 📡 [1.1] Blue Band | band | 2 | no | No explicit additional constraint exposed |
| GREEN_BAND | 📡 [1.1] Green Band | band | 3 | no | No explicit additional constraint exposed |
| RED_BAND | 📡 [1.1] Red Band | band | 4 | no | No explicit additional constraint exposed |
| NIR_BAND | 🌍 [1] NIR Band | band | 8 | no | No explicit additional constraint exposed |
| SWIR_BAND | 🌍 [1] SWIR Band (For 3 Indices Mask) | band | 11 | no | No explicit additional constraint exposed |
| APPLY_SUNGLINT | ☀️ [1.2] Apply Sunglint Correction | boolean | true | no | No explicit additional constraint exposed |
| ENABLE_MASKING | 🏖️ [1.3] Enable Automated Water Masking | boolean | true | no | No explicit additional constraint exposed |
| MASKING_METHOD | 🏖️ [1.3] Water Masking Method | enum | 0 | no | 0: Otsu (Automatic NDWI); 1: Manual NDWI Threshold; 2: 3 Indices Equation (NDWI, MNDWI, NWI); 3: Smart Hybrid (Dynamic Auto) |
| WATER_MASK_POLY | 🗺️ [1.3] Ready-made Water Mask Polygon | vector | unset (None) | yes | No explicit additional constraint exposed |
| FEATURE_SELECTION | 📊 [1.4] Output Feature Stack | enum | [1, 2, 3, 4, 5, 6, 7, 8] | no | 0: [All Raw Bands] All Bands from Input Image (Raw Reflectance / DN); 1: [All Log Bands] All Bands from Input Image (Log-Transformed); 2: [Ratio] Log(Blue) / Log(Green); 3: [Ratio] Log(Blue) / Log(Red); 4: [Ratio] Log(Coastal) / Log(Green); 5: [Ratio] Log(Green) / Log(NIR); 6: [Ratio] Log(Red) / Log(NIR); 7: [Index] NDWI (Green - NIR) / (Green + NIR); 8: [Custom] Band Math Calculator; multiple selections |
| BAND_MATH_FORMULA | 🧮 [1.4] Custom Band Math Formula (e.g. (B2-B3)/(B2+B3) or Log_B2/Log_B3) | string |  | yes | No explicit additional constraint exposed |
| APPLY_DEEPWATER | 🌊 [1.5] Apply Deep Water Filter | boolean | true | no | No explicit additional constraint exposed |
| DEEPWATER_METHOD | 🌊 [1.5] Deep Water Definition Method | enum | 2 | no | 0: Automated Knee-Point Extinction; 1: Turbidity-Invariant Log-Ratio Extinction; 2: Multi-Otsu / GMM Spectral Clustering [Recommended]; 3: Automatic (NIR Percentile Fallback); 4: Manual Polygon ROI; 5: Shallow Water Bound (OSW Polygon) |
| DEEPWATER_ROI | 🌊 [1.5] Deep Water ROI (Polygon) [Optional if Manual Mode] | vector | unset (None) | yes | No explicit additional constraint exposed |
| ENABLE_RANSAC | ━━━━━━━━━ 🛡️ [2] Enable Phase 02 Data Filtering ━━━━━━━━━ | boolean | true | no | No explicit additional constraint exposed |
| INPUT_TRAIN | 📍 [2.1] Main Training Points (ICESat-2 / In-situ) | vector | unset (None) | no | No explicit additional constraint exposed |
| FIELD_YEAR_ICESAT | 📅 [2.1] Year / Date Field (Optional for Global ICESat) | field | year | yes | parent INPUT_TRAIN |
| FIELD_DEPTH | 📏 [2.1] Depth Field | field | Field_3 | no | parent INPUT_TRAIN |
| FIELD_WEIGHT | ⚖️ [2.1] Weight Field [optional] | field | confidence | yes | parent INPUT_TRAIN |
| FILTER_MODE | 🧹 [2.2] Filtering Strategy | enum | 2 | no | 0: Linear RANSAC; 1: LS Variance Fit; 2: Huber Variance Fit |
| FILTER_NUMERATOR_BAND | 🧹 [2.2] Log-Ratio Numerator Band | band | 2 | no | No explicit additional constraint exposed |
| FILTER_DENOMINATOR_BAND | 🧹 [2.2] Log-Ratio Denominator Band | band | 3 | no | No explicit additional constraint exposed |
| ENABLE_MODELING | ━━━━━━━━━ 🤖 [3] Phase 03: Global Auto-ML SDB Modeling ━━━━━━━━━ | boolean | true | no | No explicit additional constraint exposed |
| SELECTED_ALGOS | 🤖 [3.1] Algorithms to Benchmark | enum | [3, 12, 13, 14, 15, 17] | no | 0: Linear Regression; 1: Random Forest; 2: Gradient Boosting; 3: Extra Trees; 4: Ridge; 5: Lasso; 6: ElasticNet; 7: KNN; 8: Decision Tree; 9: MLP (Neural Net); 10: SVR; 11: Huber Regressor; 12: XGBoost; 13: LightGBM; 14: CatBoost; 15: Ensemble (Average); 16: Ensemble (Median); 17: Ensemble (Stacking); 18: Ensemble (Uncertainty-Weighted Fusion); multiple selections |
| OPTIMIZER_METHOD | 🤖 [3.2] Optimizer Method | enum | 0 | no | 0: Random Search; 1: Grid Search; 2: Bayesian Search |
| FEATURE_CORR_METHOD | 🤖 [3.3] Feature Correlation Method | enum | 3 | no | 0: Disabled; 1: Pearson (Linear); 2: Spearman (Rank); 3: Automatic-RANSAC; 4: Automatic-Random Forest |
| FEATURE_CORR_THRESHOLD | 🤖 [3.3] Feature Correlation Threshold | enum | 2 | no | 0: 0.0; 1: 0.1; 2: 0.2; 3: 0.3; 4: 0.4; 5: 0.5; 6: 0.6; 7: 0.7; 8: 0.8; 9: 0.9; 10: 1.0 |
| SPATIAL_CV_P3 | 🌍 [3.4] Enable Spatial Block Cross-Validation | boolean | true | no | No explicit additional constraint exposed |
| ENABLE_DEPTH_VARIANCE_CORR | 🤖 [3.5] Enable Depth Variance Correction (Spatiotemporal Flow) | boolean | true | no | No explicit additional constraint exposed |
| ENABLE_ADAPTIVE | ━━━━━━━━━ 🎯 [4] Phase 04: Adaptive Refinement ━━━━━━━━━ | boolean | false | no | No explicit additional constraint exposed |
| FIELD_ADAPTIVE_DEPTH | 🎯 [4] Adaptive Depth Field (For Auto-discovered Control Points) | string | Field_3 | no | No explicit additional constraint exposed |
| ENABLE_DEPTH_VARIANCE_CORR_P4 | 🎛️ [4] Enable Depth Variance Correction (Datum Mean Shift) | boolean | false | no | No explicit additional constraint exposed |
| ENABLE_SPATIAL_RESIDUAL_CORR_P4 | 📍 [4] Enable Spatial Residual Correction (KNN / Kriging Grid) | boolean | true | no | No explicit additional constraint exposed |
| RESIDUAL_INTERP_METHOD | 📍 [4] Spatial Residual Interpolation Method | enum | 0 | no | 0: Standard KNN; 1: Robust KNN (Huber Weights); 2: Gaussian Process / Kriging |
| STACK_COMPONENTS_P4 | 🎯 [4] Features for Retraining | enum | [0, 1] | no | 0: Phase 03 Depth Map; 1: Residual Error Grid; multiple selections |
| ENABLE_VALIDATION | ━━━━━━━━━ 📉 [5] Phase 05: Validation & Reporting ━━━━━━━━━ | boolean | false | no | No explicit additional constraint exposed |
| FIELD_TEST_DEPTH | 📉 [5] Validation Depth Field (For Auto-discovered Validation Points) | string | Field_3 | no | No explicit additional constraint exposed |
| NUM_THREADS | ⚙️ [System] Processing Threads (Multi-processing) | number | 4 | no / advanced | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| SUNGLINT_PERCENTILE | ☀️ [Phase 01] Sunglint Deep Water % | number | 1.0 | no / advanced | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| SHRINK_EDGE_DIST | 🗺️ [Phase 01] Water Edge Shrink (Map Units, e.g. -10) | number | 0.0 | no / advanced | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| MANUAL_THRESHOLD | 🏖️ [Phase 01] Manual Water Mask Threshold | number | 0.0 | yes / advanced | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| OTSU_ADJUSTMENT | 🏖️ [Phase 01] Otsu Threshold Adjustment | number | 0.0 | no / advanced | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| MASK_KERNEL_SIZE | 🏖️ [Phase 01] Mask Cleanup Kernel Size | number | 3 | no / advanced | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| NIR_PERCENTILE_OSW | 🌊 [Phase 01] NIR Percentile for Deep Water (e.g. 10%) | number | 10.0 | no / advanced | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| OSW_MEDIAN_SIZE | 🌊 [Phase 01] OSW Mask Median Filter Size | number | 3 | no / advanced | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| FILL_INTERNAL_HOLES | 🌊 [Phase 01] Fill All Internal Holes in OSW Mask | boolean | true | no | No explicit additional constraint exposed |
| EXTRACT_POLYGON | 🌊 [Phase 01] Extract OSW Mask as Polygon | boolean | true | no | No explicit additional constraint exposed |
| RANSAC_THRESHOLD | 🧹 [Phase 02] RANSAC Threshold / Sigma Multiplier | number | 3.0 | no / advanced | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| RANSAC_MAX_TRIALS | 🧹 [Phase 02] RANSAC Maximum Trials | number | 100 | no / advanced | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| ENABLE_MAX_DEPTH_FILTER | 🛑 [Phase 02] Enable Maximum Depth Cutoff Filter | boolean | false | no / advanced | No explicit additional constraint exposed |
| MAX_DEPTH_THRESHOLD | 🛑 [Phase 02] Maximum Depth Cutoff Threshold (e.g. -30.0) | number | -30.0 | no / advanced | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| COLLISION_HANDLING | 🤖 [Phase 03] In-Situ Points Collision Handling | enum | 0 | no / advanced | 0: Keep All Points; 1: Highest Confidence; 2: Closest to Pixel Center; 3: Hybrid; 4: Strict Center |
| N_ITERATIONS | 🤖 [Phase 03] Hyperparameter Optimization Iterations | number | 20 | no / advanced | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| ENSEMBLE_SIZE | 📊 [Phase 03] Ensemble Size (Top N Models to blend) | number | 3 | no / advanced | min 2.0; max 5.0 |
| CV_FOLDS | 🎛️ [Phase 03] ML Cross-Validation Folds | number | 5 | no / advanced | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| UNCERT_TREES | 🎛️ [Phase 03] Uncertainty Model Estimators (Trees) | number | 200 | no / advanced | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| TRAIN_TEST_SPLIT | 🎛️ [Phase 03 & 04] Training Data Ratio (e.g., 0.8 for 80%) | number | 0.8 | no / advanced | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| KNN_NEIGHBORS | 📍 [Phase 04] KNN Nearest Neighbors (K) for Residuals | number | 15 | no / advanced | min 1.0; max 100.0 |
| MAX_GPR_SAMPLES | 📍 [Phase 04] Max GPR Training Samples | number | 1500 | no / advanced | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| SPATIAL_CV_P4 | 🌍 [Phase 04] Enable Spatial Block Cross-Validation | boolean | false | no / advanced | No explicit additional constraint exposed |
| FEATURE_CORR_METHOD_P4 | 🤖 [Phase 04] Feature Correlation Method | enum | 3 | no / advanced | 0: Disabled; 1: Pearson (Linear); 2: Spearman (Rank); 3: Automatic-RANSAC; 4: Automatic-Random Forest |
| FEATURE_CORR_THRESHOLD_P4 | 🤖 [Phase 04] Feature Correlation Threshold | enum | 0 | no / advanced | 0: Use Phase 03 (-1.0); 1: 0.0; 2: 0.1; 3: 0.2; 4: 0.3; 5: 0.4; 6: 0.5; 7: 0.6; 8: 0.7; 9: 0.8; 10: 0.9; 11: 1.0 |
| MEDIAN_SIZE | 🧽 [Phase 03 & 04] Output Depth Median Filter Size | number | 5 | no / advanced | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| REMOVE_POSITIVES | 🧽 [Post-Processing] Remove Positive Depths (>= 0) | boolean | true | no / advanced | No explicit additional constraint exposed |
| ENABLE_SLOPE_FILTER | 🧽 [Post-Processing] Apply Physical Slope Filter | boolean | true | no / advanced | No explicit additional constraint exposed |
| SLOPE_THRESHOLD | 🧽 [Post-Processing] Slope Filter Threshold (Degrees) | number | 35.0 | no / advanced | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| RANDOM_STATE | ⚙️ [General] Random State for ML Split | number | 42 | no / advanced | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| OUTPUT_FORMAT | ⚙️ [General] Output Raster Format (Bit Depth) | enum | 0 | no / advanced | 0: float32; 1: float64; 2: uint16 |
| SCORE_SELECTION_STRATEGY | 🎯 [Auto-ML Ranking] Model Selection Strategy / Criterion | enum | 0 | no / advanced | 0: Winner Stability (Monte Carlo Sensitivity Analysis) [Default]; 1: Highest SDB Composite Score (Max Baseline Score 0-100); 2: Highest R² Accuracy; 3: Lowest RMSE (Minimum Vertical Error); 4: Lowest wMAPE (%); 5: Lowest &#124;Bias&#124; (Zero-Mean Residual Offset); 6: Lowest MAE (Mean Absolute Error) |
| SCORE_METRICS | ⚖️ [Score Equation] Included Evaluation Metrics (Auto-Balanced) | enum | [0, 1, 2, 3, 4] | no / advanced | 0: R² Accuracy (Correlation & Explained Variance); 1: RMSE (Root Mean Squared Vertical Error); 2: wMAPE (Weighted Mean Absolute Percentage Error); 3: &#124;Bias&#124; (Zero-Mean Residual Shift Offset); 4: MAE (Mean Absolute Error); multiple selections |
| SCORE_CUSTOM_CONFIG | 🎛️ [Custom Score Matrix] Optional Weights (e.g. 'R2: 50, MAE: 50') & Simulation Settings | string | R2: 35, RMSE: 30, wMAPE: 20, Bias: 15, Rounds: 20, Variation: +/-35% | yes / advanced | No explicit additional constraint exposed |
| PARAM_RF | 🎛️ [General ML] Random Forest Hyperparameters | string | 'n_estimators':[100, 500], 'max_depth':[10, 30] | no / advanced | No explicit additional constraint exposed |
| PARAM_GB | 🎛️ [General ML] Gradient Boosting Hyperparameters | string | 'n_estimators':[100, 300], 'learning_rate':[0.05, 0.1] | no / advanced | No explicit additional constraint exposed |
| PARAM_ET | 🎛️ [General ML] Extra Trees Hyperparameters | string | 'n_estimators':[100, 500], 'max_depth':[10, 30] | no / advanced | No explicit additional constraint exposed |
| PARAM_SVR | 🎛️ [General ML] SVR Hyperparameters | string | 'C':[1, 10, 100], 'kernel':['rbf'], 'cache_size':[1000], 'max_iter':[20000] | no / advanced | No explicit additional constraint exposed |
| PARAM_MLP | 🎛️ [General ML] MLP Hyperparameters | string | 'hidden_layer_sizes':[(100,), (50, 50)], 'max_iter':[500] | no / advanced | No explicit additional constraint exposed |
| PARAM_RIDGE | 🎛️ [General ML] Ridge Hyperparameters | string | 'alpha':[0.1, 1.0] | yes / advanced | No explicit additional constraint exposed |
| PARAM_LASSO | 🎛️ [General ML] Lasso Hyperparameters | string | 'alpha':[0.01, 0.1] | yes / advanced | No explicit additional constraint exposed |
| PARAM_ELASTICNET | 🎛️ [General ML] ElasticNet Hyperparameters | string | 'l1_ratio':[0.5] | yes / advanced | No explicit additional constraint exposed |
| PARAM_KNN | 🎛️ [General ML] KNN Hyperparameters | string | 'n_neighbors':[5, 10] | yes / advanced | No explicit additional constraint exposed |
| PARAM_DT | 🎛️ [General ML] Decision Tree Hyperparameters | string | 'max_depth':[5, 10] | yes / advanced | No explicit additional constraint exposed |
| PARAM_HUBER | 🎛️ [General ML] Huber Hyperparameters | string | 'epsilon':[1.1, 1.35, 1.5] | yes / advanced | No explicit additional constraint exposed |
| PARAM_XGB | 🎛️ [General ML] XGBoost Hyperparameters | string | 'n_estimators':[100, 200], 'max_depth':[4, 6], 'learning_rate':[0.05, 0.1] | yes / advanced | No explicit additional constraint exposed |
| PARAM_LGBM | 🎛️ [General ML] LightGBM Hyperparameters | string | 'n_estimators':[100, 200], 'max_depth':[4, 6], 'learning_rate':[0.05, 0.1] | yes / advanced | No explicit additional constraint exposed |
| PARAM_CATBOOST | 🎛️ [General ML] CatBoost Hyperparameters | string | 'iterations':[100, 200], 'depth':[4, 6], 'learning_rate':[0.05, 0.1] | yes / advanced | No explicit additional constraint exposed |

## Interactions and parameter selection

ENABLE_DEPTH_VARIANCE_CORR gates year-local variance/bias correction; ENABLE_ADAPTIVE and ENABLE_VALIDATION gate their discovered inputs. A shared training layer with a single year does not automatically provide reference coverage for other years. Ambiguous folders may select the first eligible file. Inspect discovered paths and skipped-year messages.


## Implemented processing

TemporalDataScanner discovers year imagery and reference roles → SpatiotemporalSDBRunner prepares annual data → pooled features/targets include year → fit one global model and retain live models in memory → predict each year → optional year-specific bias/refinement and assessment. This differs from independently modelling and median-fusing several periods.

Equations and symbol definitions: [Methodology — Model development, selection and uncertainty](../Methodology.md). The normative branch is `SpatiotemporalSDBRunner`; this manual does not infer accuracy from the method name.

## Outputs and interpretation

These are primary implemented filenames/templates, not a guarantee that every optional output exists. `<...>` denotes a source-derived substitution, not a literal directory name.

| Filename / template | Location | Contents and interpretation |
|---|---|---|
| Global_Model/3_All_Algorithms_Benchmark.csv; Global_Model/3_Best_Global_Model.pkl | OUTPUT_MASTER_FOLDER | Shared-model comparison and export-only fitted model. |
| Year_<YYYY>/Phase_03_Initial_Modeling/3_Initial_Global_Depth_<YYYY>.tif | OUTPUT_MASTER_FOLDER | Year-specific prediction from the shared model. |
| Year_<YYYY>/Phase_03_Initial_Modeling/3_Huber_Variance_Model_<YYYY>.pkl | OUTPUT_MASTER_FOLDER | Conditional year-local fitted correction artifact; exported, not loaded from untrusted project state. |
| Year_<YYYY>/Phase_04_Adaptive_Refinement/ | OUTPUT_MASTER_FOLDER | Conditional year-specific refinement products. |

### Declared QGIS output definitions

| Output key | Description | Type |
|---|---|---|
| OUTPUT_MASTER_FOLDER | 📁 [0.3] Spatiotemporal Master Output Workspace | outputFolder |

## Assumptions, limitations and common failures

No valid years, wrong year field, missing annual imagery, ambiguous reference roles, incompatible bands, inadequate data for local corrections and extrapolating to poorly represented years. A yearly raster is not proof of measured temporal change.


[Back to public tool inventory](../Tools.md)
