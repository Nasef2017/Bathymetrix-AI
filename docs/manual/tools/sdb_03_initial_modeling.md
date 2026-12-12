# 3.3 Phase 03: Global Auto-ML SDB Modeling

`sdb_tools:sdb_03_initial_modeling` · 3. Step-by-Step Modular Pipeline

## Purpose and appropriate use

Fit and compare supervised SDB regressors, select a winner and predict the image grid. Use where reference data represent the optical/depth domain to be mapped.

## Data contract

Required feature stack, training point layer, target field and output folder. Optional prediction mask, confidence/weight field and log destination. Features must be consistent across sampling and prediction. Finite numeric targets are needed; fewer than 10 usable observations is refused. Target field sets units/datum/sign; default REMOVE_POSITIVES requires appropriate nonpositive underwater elevations.

Required/optional status below is the QGIS definition. Operational conditions in the interaction section take precedence when enabling a branch. Unknown scale, datum or CRS must be resolved from source metadata; the code cannot reconstruct missing provenance.

## Exact parameters

| Name | Interface description | Type | Default | Optional / advanced | Bounds or options / parent |
|---|---|---|---|---|---|
| INPUT_STACK | Input Feature Stack | raster | unset (None) | no | No explicit additional constraint exposed |
| INPUT_MASK | Input Water Mask | raster | unset (None) | yes | No explicit additional constraint exposed |
| INPUT_POINTS | Cleaned Training Points | vector | unset (None) | no | No explicit additional constraint exposed |
| FIELD_DEPTH | Depth Field | field | ortho_h | no | parent INPUT_POINTS |
| FIELD_WEIGHT | Weight Field | field | confidence | yes | parent INPUT_POINTS |
| SELECTED_ALGOS | Select Algorithms | enum | [3, 12, 13, 14, 15, 17] | no | 0: Linear Regression; 1: Random Forest; 2: Gradient Boosting; 3: Extra Trees; 4: Ridge; 5: Lasso; 6: ElasticNet; 7: KNN; 8: Decision Tree; 9: MLP (Neural Net); 10: SVR; 11: Huber Regressor; 12: XGBoost; 13: LightGBM; 14: CatBoost; 15: Ensemble (Average); 16: Ensemble (Median); 17: Ensemble (Stacking); 18: Ensemble (Uncertainty-Weighted Fusion); multiple selections |
| OPTIMIZER_METHOD | Optimizer | enum | 0 | no | 0: Random Search; 1: Grid Search; 2: Bayesian Search |
| COLLISION_HANDLING | Collision Handling | enum | 0 | no | 0: Keep All Points; 1: Highest Confidence; 2: Closest to Pixel Center; 3: Hybrid; 4: Strict Center |
| N_ITERATIONS | Optimization Iterations | number | 10 | no | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| ENSEMBLE_SIZE | 📊 Ensemble Size (Top N Models to blend) | number | 3 | no / advanced | min 2.0; max 5.0 |
| SPATIAL_CV | 🌍 Enable Spatial Block Cross-Validation | boolean | true | no | No explicit additional constraint exposed |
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
| UNCERT_TREES | Uncertainty Model Estimators (Trees) | number | 200 | no / advanced | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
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

SELECTED_ALGOS controls candidate families/ensembles; missing optional libraries can exclude candidates. SPATIAL_CV, CV_FOLDS, TRAIN_TEST_SPLIT and RANDOM_STATE affect internal evaluation. FEATURE_CORR_THRESHOLD is an enum index interpreted as index × 0.1 in the basic paths; Automatic-RANSAC derives its own threshold. PARAM_* strings customize supported search spaces; these are parsed literals, not commands. SCORE_METRICS/strategy/custom config jointly define ranking. Cleanup is conditional; inspect the returned OUTPUT_DEPTH_MAP rather than choosing a similarly named intermediate.


## Implemented processing

Sample finite targets and valid features → resolve same-pixel observations → select features → split and tune selected model families using configured search/CV → rank by effective score settings → refit/export winner → predict raw/filtered maps → optionally remove positive/deep/steep cells → fit an empirical residual uncertainty regressor and export artifacts. See Methodology for score, metrics, median and slope equations.

Equations and symbol definitions: [Methodology — Model development, selection and uncertainty](../Methodology.md). The normative branch is `run_phase03_initial_modeling`; this manual does not infer accuracy from the method name.

## Outputs and interpretation

These are primary implemented filenames/templates, not a guarantee that every optional output exists. `<...>` denotes a source-derived substitution, not a literal directory name.

| Filename / template | Location | Contents and interpretation |
|---|---|---|
| 3_Actual_Model_Input_Points.shp | OUTPUT_FOLDER | Eligible sampled/model-input set before split; includes features/weights where available. |
| 3_All_Algorithms_Benchmark.csv | OUTPUT_FOLDER | Internal candidate metrics, effective rankings and selection diagnostics. |
| 3_Best_Global_Model.pkl; 3_Uncertainty_Global_Model.pkl | OUTPUT_FOLDER | Joblib-exported fitted models. Export-only in hardened runtime; never load from untrusted projects. |
| 3_Initial_Global_Depth_Raw.tif; 3_Initial_Global_Depth.tif | OUTPUT_FOLDER | Raw and median-filtered selected-model predictions in target units. |
| 3_Initial_Global_Depth_Cleaned.tif; 3_Initial_Global_Depth_SlopeFiltered.tif; 3_Initial_Global_Depth_NoPositives.tif | OUTPUT_FOLDER | Conditional cleanup stages; do not assume every file is generated. |
| 3_Initial_Global_Uncertainty.tif | OUTPUT_FOLDER | Empirical 1.96-times-absolute-fit-residual proxy, not a calibrated 95% interval. |
| 3_Score_Sensitivity_Rounds.csv; 3_Model_Feature_Importance_Report.csv | OUTPUT_FOLDER | Conditional selection sensitivity and feature contribution diagnostics. |

### Declared QGIS output definitions

| Output key | Description | Type |
|---|---|---|
| OUTPUT_FOLDER | Output Folder | outputFolder |
| OUTPUT_DEPTH_MAP | Output Depth Map | outputRaster |
| BEST_R2 | Best R2 Score | outputNumber |
| BEST_RMSE | Best RMSE (m) | outputNumber |

## Assumptions, limitations and common failures

Too few valid samples, spatial groups insufficient, constant targets/features, absent model packages, unsupported search values, all models failing, memory pressure and cleanup erasing valid positive-down depths. Internal performance is not independent validation.


[Back to public tool inventory](../Tools.md)
