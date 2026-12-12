# Studio — quick guide

Click the Bathymetrix-AI Studio toolbar icon. Choose a writable project location at first use. Studio provides a guided workspace; the Processing Toolbox remains available.

| Step | Action |
|---|---|
| 1. Study area | Draw or import the polygon and confirm its extent. |
| 2. Water clarity | Rank months using NOAA Kd490 and review coverage. |
| 3. Imagery | Search or import imagery; review and accept composites. |
| 4. Reference points | Import local points or connect to SlideRule and review the downloaded points. |
| 5. Shallow water | Generate and review masks before processing. |
| 6. Processing | Train and predict depth for accepted periods. |
| 7. Control points | Apply optional correction using suitable separate controls. |
| 8. Reports & validation | Assess results with independent measurements and export. |

## Map and language

Studio includes an OSM-based map for reviewing the study area, imagery, reference points, masks and depth predictions. Online maps need internet access. Choose English, Arabic, French, Kiswahili, Japanese, Chinese, Italian or Greek in the Studio header. Use Actions for project storage, documentation and output guides.

## Pause, Resume and Cancel

- **Pause:** Request a pause in a supported operation. The Process Log shows that a pause was requested while the current operation reaches a safe checkpoint. Wait for the Paused state.
- **Resume:** Continue a paused operation. Supported operations can preserve completed work and offer Resume after reopening the same project. Do not change its scientific inputs or settings before resuming.
- **Cancel:** Request termination instead of pausing. A non-interruptible model fit, raster operation or network call may need to finish first.

The Toolbox also has execution controls in supported custom algorithm dialogs. Pause is cooperative, not an instant freeze of every library call. Some unfinished units or read-only analyses may be recomputed when resumed. Closing QGIS during a live job is not guaranteed to preserve every operation. Use the actual saved pause record and status before closing.

See the [tutorial](Tutorial_Guide.md) and [scientific workflow](Studio_Scientific_Protocol.md).


## Working through the eight steps

**Study area:** Draw or import the boundary and inspect the map extent. Keep the study polygon and CRS; a large study area may require substantial memory and storage.

**Water clarity:** Review the Kd490 ranking together with valid coverage. Select periods with suitable optical conditions, rather than assuming the highest-ranked month will always deliver the best SDB.

**Imagery:** Check the selected scenes, source dates, bands, NoData and reflectance scaling. A monthly RGB preview is not the complete numerical predictor dataset. Accept suitable composites before proceeding.

**Reference points:** Choose local measurements or the authenticated ATL24 route. Inspect confidence, depth distribution and spatial coverage. Record reference datum and keep separate control and validation datasets.

**Shallow water:** Inspect candidate masks over the imagery, especially near reefs, turbid water, the coastline and deep-water edges. Accept a mask only after review.

**Processing:** Check the selected settings and start the model workflow. Follow period and processing status in the Process Log. Model benchmarks and feature-selection records describe the internal selection process. Studio uses Median fusion of accepted period maps.

**Control points:** If suitable independent control observations are available, use the applicable correction mode. Review the mean shift, residual surface and final corrected map. Controls used for correction cannot also provide an independent validation.

**Reports and validation:** Import independent observations, inspect reference coverage and datum, compare maps and metrics, then export the accepted outputs. Use [Outputs, Materials and cache](Outputs_and_Cache.md) to identify the files generated at each stage.

## Execution control — practical guidance

1. Click Pause during a supported active operation and wait until the Process Log confirms Paused. A request is not an immediate freeze.
2. Resume to continue from the supported saved state. If reopening is offered, open the same project without changing its inputs or deleting checkpoints.
3. Do not treat an interrupted library call as a completed checkpoint. Some unfinished work can be repeated; a failed or incomplete output should not be interpreted as final.
4. Cancel when you intend to stop rather than temporarily suspend the operation. Allow the current non-interruptible call to return.
5. Save the project and preserve source materials, checkpoints and logs before closing. A crash or forced shutdown may leave incomplete products.

In the Toolbox, use the controls offered by the Bathymetrix-AI custom processing dialogs. Standard QGIS batch/modeler execution may not expose the same interactive controls.
