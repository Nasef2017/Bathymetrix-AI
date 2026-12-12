# Developer and API reference

The QGIS Processing interface is the stable public automation entry point. Provider ID is `sdb_tools`; the [tool reference](Tools.md) lists the 15 registered IDs, their parameter keys, exact defaults and declared outputs. The provider registration is `qgis_interface/provider.py:SdbProvider.loadAlgorithms`.

## Main implementation boundaries

| Interface/workflow | Implementation |
|---|---|
| Phase 01 | core/processing/preprocess.py:run_phase01_preprocessing |
| Phase 02 | core/processing/filtering.py:run_phase02_filtering |
| Phase 03 | core/ml/trainers.py:run_phase03_initial_modeling |
| Phase 04 | core/ml/evaluators.py:run_phase04_spatial_retraining |
| Phase 05 | core/processing/reporting.py:run_phase05_reporting |
| Single-Scene | core/pipeline.py:run_master_pipeline |
| SpatioSpectral | core/spectral/spatiospectral_runner.py:SpatioSpectralSDBRunner |
| Spatiotemporal | core/temporal/data_scanner.py:TemporalDataScanner; spatiotemporal_runner.py:SpatiotemporalSDBRunner |
| Fusion | core/spectral/aggregation.py:spatiospectral_aggregate |
| Studio scientific processing | core/studio_adapters/stage3_engine.py:run_saved_project |
| Studio additive correction | core/studio_adapters/spatial_correction.py:run |
| Shared feature/protocol definitions | core/ml/scientific_protocol.py |
| Layout resolution | core/studio_adapters/runtime_paths.py |
| Dependency definitions | infrastructure/dependency_manager.py:DEPENDENCY_SPECS |

Interface parameters can be inherited or translated by an orchestrator before reaching a modular routine. Use the actual target algorithm's definitions rather than importing defaults from another workflow. Processing return dictionaries can contain conditional keys and paths beyond explicitly declared QGIS outputs; handle absent optional values explicitly and inspect returned primary paths.

Standalone core functions use internal contracts, not a general third-party stable API. Their inputs can include QGIS context/layers/feedback, model and raster metadata and workflow state. The `return_live_models` keyword in Phase 03 exists for internal in-memory handoff to the temporal runner; exported model artifacts are not loaded to implement resume.

The saved Studio project uses project.json plus source/provenance and accepted-selection records. Layout resolution supports existing unmarked projects and new marked layout-2 projects. Do not infer the layout from one folder name, rewrite absolute scientific references casually, or deserialize arbitrary model/project objects. Supported runtime paths and safe data checkpoints define the application contract.

The source files/functions listed above identify the implementation boundaries for maintenance and integration.
