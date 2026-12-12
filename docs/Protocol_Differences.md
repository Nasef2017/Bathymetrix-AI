# Studio, Toolbox and published study

The [published study](https://doi.org/10.3390/rs18234182) provides methodological background. The workflows have different settings.

| Item | Studio | Toolbox / study |
|---|---|---|
| Sunglint | Disabled | Toolbox provides correction options; the study used correction. |
| Features | Sensor-specific log bands and ratios | Configurable by tool. |
| Fusion | Median of accepted period maps | Toolbox provides alternative fusion and the public scenario comparison. |
| Imagery | Downloaded or imported reflectance composites | The study used Sentinel-2 composites prepared in Google Earth Engine. |

Use the actual tool parameters and report the data, settings and version used.


## Why the differences matter

- A monthly reflectance composite combines observations before inversion. Post-inversion aggregation combines already estimated depth maps. They are different operations.
- Studio combines accepted period maps by Median. The public Toolbox Post-SpatioSpectral Fusion & Scenario Benchmark can compare temporal subsets; it is not a Studio step.
- The published study used a particular data-selection, correction and independent assessment design. Citing the study does not imply that all default settings in this release reproduce that experiment.
- Report the exact workflow, dates, band mapping, model selection, masks, correction mode, reference roles and validation support used.

## Vertical reference and sign

- **Toolbox:** the selected depth/elevation field defines the model target. EGM2008 is not imposed automatically. Align all training, control, validation and multi-period data before use.
- **Studio:** Stage 3 writes EGM2008 signed-elevation tags; imported or control data routed through MSL have no additional geoid shift to EGM2008. Inspect source datum and conversion provenance, including Stage 4 tags.
- **Both:** empirical mean-shift correction is distinct from vertical datum conversion. See [Vertical reference, depth sign and units](../Outputs_Description.md#vertical-reference-depth-sign-and-units--processing-toolbox).
