# Project folders — approved public v9.0 layout

New Studio projects use a phase-first folder layout. Scientific filenames, numerical calculations, units, parameter defaults and the 15 public tools are unchanged. `Scene_01_2023-04` is an example: the ordinal, year and month come from the selected observations, not a fixed date.

```text
Project/
  00_Materials/
    Study_Area/
    Imagery/Source_Scenes/
    ICESat-2/
    InSitu/
    Control_Points/
  Phase_01_Preprocessing/
    Water_Clarity/
    Monthly_Composites/RGB/
    Monthly_Composites/Spectral/
    Imported_Composites/
    Water_Mask/
    OSW/
    Scene_01_YYYY-MM/
  Phase_02_Filtering/
    Scene_01_YYYY-MM/
  Phase_03_Initial_Modeling/
    Scene_01_YYYY-MM/
      Model_Search/
      Trained_Model/
      3_Initial_Global_Depth_Raw.tif
      3_Initial_Global_Depth_Median.tif
      3_Initial_Global_Depth_Cleaned.tif
    Aggregated_Results/
      Aggregated_Depth_Median.tif
  Phase_04_Adaptive_Refinement/
  Phase_05_Scientific_Validation/
    Figures/
    Tables/
    Reports/
  99_Cache/
  project.json
  project_layout.json
  process.log
  Folder_Guide.html
  Outputs_Index.csv
```

Only folders required by the current workflow contain data. Raw source snapshots stay in Materials; monthly composites, water clarity, water/OSW preparation and scene feature stacks are Phase 01 outputs. Filtered training observations and their diagnostics belong to Phase 02. Model comparison, fitted-model exports, raw/median/cleaned monthly maps and temporal aggregation belong to Phase 03. Correction is Phase 04, and validation figures, tables and reports are Phase 05.

Original source files outside the project remain where the user selected them. Existing import/snapshot policies are preserved: this folder change does not silently copy, move or rename every external input. `Study_Area` and `Control_Points` are available organizational folders; existing study-boundary products and external control references remain recorded in the project and their scientific phase outputs. The guide indexes folders actually used.

`99_Cache` contains auxiliary layer/quality previews, view receipts, data checkpoints and previous-result backups. Deleting checkpoints loses saved progress; previous-result backups may be irreplaceable. The separately configured shared Studio cache remains in its existing location. The project cache and that shared cache have different scopes.

## Existing projects

An existing unmarked `project.json`, `Materials`, `derived`, `cache`, `Aggregated_Results` or `Scene_*` tree identifies the earlier layout. Such projects continue to read and write their original paths. No automatic migration or relocation is performed. Existing absolute source references remain valid, subject to the original integrity/input checks.

New projects are pinned by `project_layout.json`, whose only supported new schema is `bathymetrix.project-layout`, version 2. Keep this file with `project.json`. An unsupported/corrupt marker raises a clear error instead of guessing an output location. Marker values cannot specify arbitrary paths.

Both old and new result paths are accepted by project containment checks, correction baselines, validation, figure caches and exports. Reset translates ownership to the pinned layout. A Stage 3 Reset targets per-scene computation directories and its combined products; it does not delete Materials or Phase 01 Water Clarity, composites, Water Mask or OSW review folders. Interrupted Reset recovery understands phase-first scene paths.

## Sharing results

The existing clean export uses `00_Materials` plus the five approved phase names. It remains a results package, not a replacement for `project.json` and its full working project. Existing export filenames such as `Global_SDB.tif`, `SDB_Raw.tif` and `SDB_Filtered.tif` retain their established export names. Working-project scientific filenames also retain their established names; only directory placement changes.

Use `Folder_Guide.html` for readable explanations and `Outputs_Index.csv` for a searchable index. They show actual legacy locations when an older project is opened, rather than promising the new layout for files that have not moved.
