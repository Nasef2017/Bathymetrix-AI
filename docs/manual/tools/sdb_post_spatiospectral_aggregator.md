# 4.1 Post-SpatioSpectral Fusion & Scenario Benchmark (S00–Sxx)

`sdb_tools:sdb_post_spatiospectral_aggregator` · 4. Post-Processing & Dynamics

## Purpose and appropriate use

Fuse existing SpatioSpectral scene results or compare supported temporal scenarios without reacquiring imagery. Use an actual compatible results workspace.

## Data contract

Existing INPUT_WORKSPACE, output folder, execution/fusion mode and optional correction/validation inputs. Scene results must contain discoverable maps/benchmarks/masks. Common-point evaluation requires usable reference support; all levels must share units, sign and datum.

Required/optional status below is the QGIS definition. Operational conditions in the interaction section take precedence when enabling a branch. Unknown scale, datum or CRS must be resolved from source metadata; the code cannot reconstruct missing provenance.

## Exact parameters

| Name | Interface description | Type | Default | Optional / advanced | Bounds or options / parent |
|---|---|---|---|---|---|
| EXECUTION_MODE | ⚙️ [0.0] Execution Mode | enum | 0 | no | 0: Run Both (SpatioSpectral Fusion + Temporal Scenarios Benchmark); 1: SpatioSpectral Fusion / Aggregation Only; 2: Temporal Scenarios Benchmark Only (S00–Sxx) |
| INPUT_WORKSPACE | 📁 [0.1] SpatioSpectral Workspace (Scene_*) OR Folder of Period SDB Maps (T1..Tn) | file | unset (None) | no | All files (*.*) |
| EVALUATE_COMMON_POINTS | 🎯 [0.1b] Evaluate Temporal Scenarios on Exact Common Valid Points | boolean | true | no | No explicit additional constraint exposed |
| SPATIOSPECTRAL_AGGREGATION | 🧩 [0.2] SpatioSpectral Aggregation Method | enum | 4 | no | 0: Median; 1: Mean; 2: Max (Deepest); 3: Min (Shallowest); 4: Weighted Median (R2/RMSE); 5: Weighted Mean (R2/RMSE); 6: Select Best Scene (High R2 / Low RMSE) |
| OUTPUT_FOLDER | 📁 [0.3] Output Folder | folderDestination | unset (None) | no | No explicit additional constraint exposed |
| ENABLE_ADAPTIVE | ━━━━━━━━━ 🎯 [4] Phase 04: Adaptive Refinement ━━━━━━━━━ | boolean | false | no | No explicit additional constraint exposed |
| STACK_COMPONENTS_P4 | 🎯 [4] Features for Retraining | enum | [0, 1] | no | 0: Phase 03 Depth Map; 1: Residual Error Grid; multiple selections |
| RESIDUAL_INTERP_METHOD | 📍 [4] Spatial Residual Interpolation Method | enum | 0 | no | 0: Standard KNN; 1: Robust KNN (Huber Weights); 2: Gaussian Process / Kriging |
| INPUT_ADAPTIVE_TRAIN | 🎯 [4] Adaptive Points | vector | unset (None) | yes | No explicit additional constraint exposed |
| FIELD_ADAPTIVE_DEPTH | 🎯 [4] Adaptive Depth Field | field | ortho_h | yes | parent INPUT_ADAPTIVE_TRAIN |
| ENABLE_DEPTH_VARIANCE_CORR_P4 | 🎛️ [4] Enable Depth Variance Correction (Datum Mean Shift) | boolean | false | no | No explicit additional constraint exposed |
| ENABLE_SPATIAL_RESIDUAL_CORR_P4 | 📍 [4] Enable Spatial Residual Correction (KNN / Kriging Grid) | boolean | true | no | No explicit additional constraint exposed |
| ENABLE_VALIDATION | ━━━━━━━━━ 📉 [5] Phase 05: Validation & Reporting ━━━━━━━━━ | boolean | false | no | No explicit additional constraint exposed |
| INPUT_TEST | 📉 [5] Validation Points | vector | unset (None) | yes | No explicit additional constraint exposed |
| FIELD_TEST_DEPTH | 📉 [5] Validation Depth Field | field | ortho_h | yes | parent INPUT_TEST |
| ENABLE_MAX_DEPTH_FILTER | 🛑 [Phase 02] Enable Maximum Depth Cutoff Filter | boolean | false | no / advanced | No explicit additional constraint exposed |
| MAX_DEPTH_THRESHOLD | 🛑 [Phase 02] Maximum Depth Cutoff Threshold (e.g. -30.0) | number | -30.0 | no / advanced | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| KNN_NEIGHBORS | 📍 [Phase 04] KNN Nearest Neighbors (K) for Residuals | number | 15 | no / advanced | min 1.0; max 100.0 |
| MAX_GPR_SAMPLES | 📍 [Phase 04] Max GPR Training Samples | number | 1500 | no / advanced | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| SPATIAL_CV_P4 | 🌍 [Phase 04] Enable Spatial Block Cross-Validation | boolean | false | no / advanced | No explicit additional constraint exposed |
| FEATURE_CORR_METHOD_P4 | 🤖 [Phase 04] Feature Correlation Method | enum | 3 | no / advanced | 0: Disabled; 1: Pearson (Linear); 2: Spearman (Rank); 3: Automatic-RANSAC; 4: Automatic-Random Forest |
| FEATURE_CORR_THRESHOLD_P4 | 🤖 [Phase 04] Feature Correlation Threshold | enum | 0 | no / advanced | 0: Use Phase 03 (-1.0); 1: 0.0; 2: 0.1; 3: 0.2; 4: 0.3; 5: 0.4; 6: 0.5; 7: 0.6; 8: 0.7; 9: 0.8; 10: 0.9; 11: 1.0 |
| REMOVE_POSITIVES | 🧽 [Post-Processing] Remove Positive Depths (>= 0) | boolean | true | no / advanced | No explicit additional constraint exposed |
| ENABLE_SLOPE_FILTER | 🧽 [Post-Processing] Apply Physical Slope Filter | boolean | true | no / advanced | No explicit additional constraint exposed |
| SLOPE_THRESHOLD | 🧽 [Post-Processing] Slope Filter Threshold (Degrees) | number | 35.0 | no / advanced | min -1.7976931348623157e+308; max 1.7976931348623157e+308 |
| SCORE_SELECTION_STRATEGY | 🎯 [Auto-ML Ranking] Model Selection Strategy / Criterion | enum | 0 | no / advanced | 0: 0 - Winner Stability (Monte Carlo Sensitivity Analysis) [Recommended]; 1: 1 - Max SDB Composite Score (0-100 Benchmark Matrix); 2: 2 - Highest R2 (Variance Explained); 3: 3 - Lowest RMSE (Overall Vertical Error); 4: 4 - Lowest wMAPE (Shallow-Depth Relative Error); 5: 5 - Lowest &#124;Bias&#124; (Zero-Mean Residual Offset); 6: 6 - Lowest MAE (Mean Absolute Error) |
| SCORE_METRICS | ⚖️ [Score Equation] Included Evaluation Metrics (Auto-Balanced) | enum | [0, 1, 2, 3, 4] | no / advanced | 0: R2 Accuracy (Correlation & Fit); 1: RMSE (Root Mean Squared Error in meters); 2: wMAPE (Weighted Mean Absolute Percentage Error %); 3: &#124;Bias&#124; (Zero-Mean Residual Offset in meters); 4: MAE (Mean Absolute Error in meters); multiple selections |
| SCORE_CUSTOM_CONFIG | 🎛️ [Custom Score Matrix] Optional Weights (e.g. 'R2: 50, MAE: 50') & Simulation Settings | string | R2: 35, RMSE: 30, wMAPE: 20, Bias: 15, Rounds: 20, Variation: +/-35% | yes / advanced | No explicit additional constraint exposed |

## Interactions and parameter selection

EXECUTION_MODE selects the path; SPATIOSPECTRAL_AGGREGATION sets the fusion rule. EVALUATE_COMMON_POINTS controls support comparability where used by the scenario path. ENABLE_ADAPTIVE/ENABLE_VALIDATION require their corresponding point fields/inputs and can change final outputs. Scenario identifiers and directories are dynamic; inspect the returned result and catalogue expressions.


## Implemented processing

Discover eligible scene products and metadata → branch to fusion or TemporalScenarioBenchmark → compute method-specific weights/select members → align/fuse maps and support masks → optionally perform Phase 04/05 → report aggregate/scenario comparisons. This tool exposes the scenario implementation; the underlying module is not separately registered.

Equations and symbol definitions: [Methodology — Cleaning and fusion](../Methodology.md). The normative branch is `processAlgorithm`; this manual does not infer accuracy from the method name.

## Outputs and interpretation

These are primary implemented filenames/templates, not a guarantee that every optional output exists. `<...>` denotes a source-derived substitution, not a literal directory name.

| Filename / template | Location | Contents and interpretation |
|---|---|---|
| Aggregated_Depth_<method_tag>.tif; Aggregated_Intersection_Mask.tif | Selected aggregate/output directory | Consolidated prediction and available common-mask support. |
| S00…Sxx scenario folders and comparison tables | OUTPUT_FOLDER | Conditional scenario outputs; exact membership/labels follow the selected mode, not a fixed count promised for every workspace. |
| Phase_04_Adaptive_Refinement/; Phase_05_Scientific_Validation/ | Aggregate/scenario directories | Conditional correction/validation products retaining phase filenames. |

### Declared QGIS output definitions

| Output key | Description | Type |
|---|---|---|
| OUTPUT_FOLDER | 📁 [0.3] Output Folder | outputFolder |

## Assumptions, limitations and common failures

Empty/incompatible workspace, ambiguous scene maps, missing metrics/weights, insufficient common observations and noncomparable validation support. Scenario superiority on internal/selection observations is not independent accuracy.


[Back to public tool inventory](../Tools.md)
