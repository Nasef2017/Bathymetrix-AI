# 3.4 Phase 04: Adaptive Spatial Refinement

`sdb_tools:sdb_phase4_adaptive` · 3. Step-by-Step Modular Pipeline

## Purpose and appropriate use

Refine an existing SDB map using controls, mathematical corrections or configured stacked ML predictors. Appropriate only when controls and selected predictor components are scientifically justified.

## Data contract

Required global depth raster, original feature raster, training/control points, target field and output folder; optional mask/log. All grids and point target levels must be compatible. CRS must support metre distances. Controls used to correct cannot serve as independent validation.

Required/optional status below is the QGIS definition. Operational conditions in the interaction section take precedence when enabling a branch. Unknown scale, datum or CRS must be resolved from source metadata; the code cannot reconstruct missing provenance.

## Exact parameters

| Name | Interface description | Type | Default | Optional / advanced | Bounds or options / parent |
|---|---|---|---|---|---|
| INPUT_GLOBAL_RASTER | Input Phase 03 Depth Map | raster | unset (None) | no | No explicit additional constraint exposed |
| INPUT_ORIGINAL_FEAT | Input Feature Stack (Phase 01) | raster | unset (None) | no | No explicit additional constraint exposed |
| INPUT_MASK | Input Water Mask | raster | unset (None) | yes | No explicit additional constraint exposed |
| INPUT_TRAIN | Residual Calibration Points | vector | unset (None) | no | No explicit additional constraint exposed |
| FIELD_TRAIN | Depth Field | field | ortho_h | no | parent INPUT_TRAIN |
| STACK_COMPONENTS | Features for Retraining | enum | [1, 2] | no | 0: Feature Stack (Phase 01); 1: Phase 03 Depth Map; 2: Residual Error Grid; multiple selections |
| SELECTED_ALGOS | Refinement Algorithms | enum | [3, 12, 13, 14, 15, 17] | no | 0: Linear Regression; 1: Random Forest; 2: Gradient Boosting; 3: Extra Trees; 4: Ridge; 5: Lasso; 6: ElasticNet; 7: KNN; 8: Decision Tree; 9: MLP (Neural Net); 10: SVR; 11: Huber Regressor; 12: XGBoost; 13: LightGBM; 14: CatBoost; 15: Ensemble (Average); 16: Ensemble (Median); 17: Ensemble (Stacking); 18: Ensemble (Uncertainty-Weighted Fusion); multiple selections |
| OPTIMIZER_METHOD | Optimizer | enum | 0 | no | 0: Random Search; 1: Grid Search; 2: Bayesian Search |
| COLLISION_HANDLING | Collision Handling | enum | 0 | no | 0: Keep All; 1: Highest Conf; 2: Closest; 3: Hybrid; 4: Strict Center |
| N_ITERATIONS | Optimization Iterations | number | 10 | no | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| ENABLE_DEPTH_VARIANCE_CORR | 🎛️ Enable Depth Variance Correction (Datum Mean Shift) | boolean | false | no | No explicit additional constraint exposed |
| ENABLE_SPATIAL_RESIDUAL_CORR | 📍 Enable Spatial Residual Correction (KNN / Kriging Error Grid) | boolean | true | no | No explicit additional constraint exposed |
| RESIDUAL_INTERP_METHOD | 📍 Spatial Residual Interpolation Method | enum | 0 | no | 0: Standard KNN; 1: Robust KNN (Huber Weights); 2: Gaussian Process / Kriging |
| KNN_NEIGHBORS | 📍 KNN Nearest Neighbors (K) | number | 15 | no / advanced | min 1.0; max 100.0 |
| SPATIAL_CV | 🌍 Enable Spatial Block Cross-Validation | boolean | false | no / advanced | No explicit additional constraint exposed |
| ENSEMBLE_SIZE | 📊 Ensemble Size (Top N Models to blend) | number | 3 | no / advanced | min 2.0; max 5.0 |
| FEATURE_CORR_METHOD | Feature Correlation Method | enum | 3 | no | 0: Disabled; 1: Pearson (Linear); 2: Spearman (Rank); 3: Automatic-RANSAC; 4: Automatic-Random Forest |
| FEATURE_CORR_THRESHOLD | Feature Correlation Threshold | enum | 2 | no | 0: 0.0; 1: 0.1; 2: 0.2; 3: 0.3; 4: 0.4; 5: 0.5; 6: 0.6; 7: 0.7; 8: 0.8; 9: 0.9; 10: 1.0 |
| MEDIAN_SIZE | Output Median Filter Size | number | 3 | no | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| OUTPUT_FOLDER | Output Folder | folderDestination | unset (None) | no | No explicit additional constraint exposed |
| LOG_FILE | Log File (Optional) | file | unset (None) | yes | All files (*.*) |
| TRAIN_TEST_SPLIT | Training Data Ratio (e.g., 0.8 for 80%) | number | 0.8 | no / advanced | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| RANDOM_STATE | Random State | number | 42 | no / advanced | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| NUM_THREADS | Num Threads (n_jobs) | number | -1 | no / advanced | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| OUTPUT_FORMAT | Output Format | enum | 0 | no / advanced | 0: float32; 1: float64; 2: uint16 |
| CV_FOLDS | ML Cross-Validation Folds | number | 5 | no / advanced | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| MAX_GPR_SAMPLES | Max GPR Training Samples | number | 1500 | no / advanced | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| PARAM_RF | RF Params | string | 'n_estimators':[100, 500], 'max_depth':[10, 30] | yes / advanced | No explicit additional constraint exposed |
| PARAM_GB | GB Params | string | 'n_estimators':[100, 300], 'learning_rate':[0.05, 0.1] | yes / advanced | No explicit additional constraint exposed |
| PARAM_ET | ET Params | string | 'n_estimators':[100, 500], 'max_depth':[10, 30] | yes / advanced | No explicit additional constraint exposed |
| PARAM_SVR | SVR Params | string | 'C':[1, 10, 100], 'kernel':['rbf'], 'cache_size':[1000], 'max_iter':[20000] | yes / advanced | No explicit additional constraint exposed |
| PARAM_MLP | MLP Params | string | 'hidden_layer_sizes':[(100,), (50, 50)], 'max_iter':[500] | yes / advanced | No explicit additional constraint exposed |
| PARAM_RIDGE | Ridge Params | string | 'alpha':[0.1, 1.0] | yes / advanced | No explicit additional constraint exposed |
| PARAM_LASSO | Lasso Params | string | 'alpha':[0.01, 0.1] | yes / advanced | No explicit additional constraint exposed |
| PARAM_ELASTICNET | ElasticNet Params | string | 'l1_ratio':[0.5] | yes / advanced | No explicit additional constraint exposed |
| PARAM_KNN | KNN Params | string | 'n_neighbors':[5, 10] | yes / advanced | No explicit additional constraint exposed |
| PARAM_DT | Decision Tree Params | string | 'max_depth':[5, 10] | yes / advanced | No explicit additional constraint exposed |
| PARAM_HUBER | Huber Params | string | 'epsilon':[1.1, 1.35, 1.5] | yes / advanced | No explicit additional constraint exposed |
| PARAM_XGB | XGBoost Params | string | 'n_estimators':[100, 200], 'max_depth':[4, 6], 'learning_rate':[0.05, 0.1] | yes / advanced | No explicit additional constraint exposed |
| PARAM_LGBM | LightGBM Params | string | 'n_estimators':[100, 200], 'max_depth':[4, 6], 'learning_rate':[0.05, 0.1] | yes / advanced | No explicit additional constraint exposed |
| PARAM_CATBOOST | CatBoost Params | string | 'iterations':[100, 200], 'depth':[4, 6], 'learning_rate':[0.05, 0.1] | yes / advanced | No explicit additional constraint exposed |
| REMOVE_POSITIVES | 🧽 [Cleanup] Remove Positive Depths (>= 0) | boolean | true | yes / advanced | No explicit additional constraint exposed |
| ENABLE_SLOPE_FILTER | 🧽 [Cleanup] Apply Slope Filter (Remove sharp jumps) | boolean | true | yes / advanced | No explicit additional constraint exposed |
| SLOPE_THRESHOLD | 🧽 [Cleanup] Slope Filter Threshold (Degrees) | number | 35.0 | yes / advanced | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| MAX_DEPTH_THRESHOLD | 🧽 [Cleanup] Max Depth Threshold (e.g. -30.0) | number | -30.0 | yes / advanced | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| SCORE_SELECTION_STRATEGY | 🎯 [Auto-ML Ranking] Model Selection Strategy / Criterion | enum | 0 | no / advanced | 0: Winner Stability (Monte Carlo Sensitivity Analysis) [Default]; 1: Highest SDB Composite Score (Max Baseline Score 0-100); 2: Highest R² Accuracy; 3: Lowest RMSE (Minimum Vertical Error); 4: Lowest wMAPE (%); 5: Lowest &#124;Bias&#124; (Zero-Mean Residual Offset); 6: Lowest MAE (Mean Absolute Error) |
| SCORE_METRICS | ⚖️ [Score Equation] Included Evaluation Metrics (Auto-Balanced) | enum | [0, 1, 2, 3, 4] | no / advanced | 0: R² Accuracy (Correlation & Explained Variance); 1: RMSE (Root Mean Squared Vertical Error); 2: wMAPE (Weighted Mean Absolute Percentage Error); 3: &#124;Bias&#124; (Zero-Mean Residual Shift Offset); 4: MAE (Mean Absolute Error); multiple selections |
| SCORE_CUSTOM_CONFIG | 🎛️ [Custom Score Matrix] Optional Weights (e.g. 'R2: 50, MAE: 50') & Simulation Settings | string | R2: 35, RMSE: 30, wMAPE: 20, Bias: 15, Rounds: 20, Variation: +/-35% | yes / advanced | No explicit additional constraint exposed |

## Interactions and parameter selection

STACK_COMPONENTS selects which feature/baseline/residual predictors are present. ENABLE_DEPTH_VARIANCE_CORR and ENABLE_SPATIAL_RESIDUAL_CORR determine correction components; RESIDUAL_INTERP_METHOD, KNN_NEIGHBORS and MAX_GPR_SAMPLES control the selected spatial method. Mathematical correction can bypass ML benchmarking, so a benchmark CSV is not guaranteed. Model, score, CV and cleanup controls follow their own Phase 04 defaults.


## Implemented processing

Extract baseline/control pairs → derive residual and optional depth-dependent correction → interpolate a spatial residual if enabled → either apply the mathematical additive branch or build the selected predictor stack and benchmark/refit adaptive regressors → write corrected/refined map, uncertainty and enabled cleanup stages. Consult the branch conditions in run_phase04_spatial_retraining; this is not identical to Studio correction.

Equations and symbol definitions: [Methodology — Vertical alignment, tidal levels and correction](../Methodology.md). The normative branch is `run_phase04_spatial_retraining`; this manual does not infer accuracy from the method name.

## Outputs and interpretation

These are primary implemented filenames/templates, not a guarantee that every optional output exists. `<...>` denotes a source-derived substitution, not a literal directory name.

| Filename / template | Location | Contents and interpretation |
|---|---|---|
| 4-Residual_Error_Map.tif | OUTPUT_FOLDER | Estimated spatial residual correction in target units, when enabled. |
| Phase4_Adaptive_Depth_Raw.tif; Phase4_Adaptive_Depth.tif | OUTPUT_FOLDER | Mathematical correction branch raw/final surfaces. |
| Phase4_Input_Stack.tif; 4-Refined_Model.tif | OUTPUT_FOLDER | Conditional ML refinement predictor stack and prediction. |
| 4-Refined_Uncertainty.tif | OUTPUT_FOLDER | Empirical uncertainty proxy where fitting succeeds. |
| 4_All_Algorithms_Benchmark.csv; 4_Phase04_Adaptive_Model.pkl | OUTPUT_FOLDER | Conditional adaptive-model comparison/export, not loaded by hardened project resume. |
| 4_Phase04_Depth_Cleaned.tif; 4_Phase04_Depth_SlopeFiltered.tif; 4_Phase04_Depth_NoPositives.tif | OUTPUT_FOLDER | Enabled cleanup intermediates. |

### Declared QGIS output definitions

| Output key | Description | Type |
|---|---|---|
| OUTPUT_FOLDER | Output Folder | outputFolder |
| OUTPUT_FINAL | Output Final Adaptive Depth Map | outputRaster |
| BEST_R2 | Best Adaptive Model R2 Score | outputNumber |

## Assumptions, limitations and common failures

Incompatible raster grids/CRS, too few usable controls, controls concentrated in a small region, residual extrapolation far from controls, unsupported stack combinations, GPR cost and positive-depth cleanup losses. Refinement is not guaranteed to improve independent accuracy.


[Back to public tool inventory](../Tools.md)
