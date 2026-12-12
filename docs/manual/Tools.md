# Public tools and exact parameter reference

QGIS-instantiated definitions from the supplied fixed archive. All 15 tools and 500 parameter definitions are covered. Defaults are actual defaultValue() values, not recommendations. Empty optional fields can be required by an enabled branch. Enum indices start at zero; raster band numbers start at one. Infinite-scale numeric sentinels are QGIS bounds rather than meaningful scientific recommendations.

Each page includes purpose, data contract, parameter interactions, processing steps, outputs and limitations. [Shared scientific equations](Methodology.md), [all dependencies](Dependencies.md) provide detail.

| Tool ID | Interface title | Parameters |
|---|---|---|
| `sdb_tools:sdb_02_filtering` | [3.2 Phase 02: In-Situ Filtering & RANSAC](tools/sdb_02_filtering.md) | 9 |
| `sdb_tools:sdb_03_initial_modeling` | [3.3 Phase 03: Global Auto-ML SDB Modeling](tools/sdb_03_initial_modeling.md) | 43 |
| `sdb_tools:sdb_05_reporting` | [3.5 Phase 05: Scientific Validation & Assessment](tools/sdb_05_reporting.md) | 7 |
| `sdb_tools:sdb_06_coastal_dynamics` | [4.2 Coastal Dynamics & Sediment Transport](tools/sdb_06_coastal_dynamics.md) | 15 |
| `sdb_tools:sdb_icesat2_datum_alignment` | [2.3 ICESat-2 Vertical Datum Alignment (EGM2008 -> Local Datum)](tools/sdb_icesat2_datum_alignment.md) | 9 |
| `sdb_tools:sdb_master_orchestrator` | [1.1 SDB Single-Scene Masterflow](tools/sdb_master_orchestrator.md) | 90 |
| `sdb_tools:sdb_phase1_preprocessing` | [3.1 Phase 01: Pre-processing & Indices](tools/sdb_phase1_preprocessing.md) | 28 |
| `sdb_tools:sdb_phase4_adaptive` | [3.4 Phase 04: Adaptive Spatial Refinement](tools/sdb_phase4_adaptive.md) | 48 |
| `sdb_tools:sdb_post_spatiospectral_aggregator` | [4.1 Post-SpatioSpectral Fusion & Scenario Benchmark (S00–Sxx)](tools/sdb_post_spatiospectral_aggregator.md) | 28 |
| `sdb_tools:sdb_spatial_error_maps` | [4.3 Spatial Error Map Generator (Before vs. After)](tools/sdb_spatial_error_maps.md) | 6 |
| `sdb_tools:sdb_spatiospectral_flow` | [1.2 SDB SpatioSpectral Masterflow (Multi-Scene)](tools/sdb_spatiospectral_flow.md) | 91 |
| `sdb_tools:sdb_spatiotemporal_flow` | [1.3 SDB Spatiotemporal Masterflow (Multi-Year)](tools/sdb_spatiotemporal_flow.md) | 89 |
| `sdb_tools:sentinel2_imagery_downloader` | [2.1 Satellite Imagery Downloader (Sentinel-2A & Landsat-8/9)](tools/sentinel2_imagery_downloader.md) | 17 |
| `sdb_tools:sliderule_icesat2_downloader` | [2.2 ICESat-2 Data Downloader (ATL24)](tools/sliderule_icesat2_downloader.md) | 11 |
| `sdb_tools:tidal_datum_converter` | [2.4 Tidal Datum Converter](tools/tidal_datum_converter.md) | 9 |
