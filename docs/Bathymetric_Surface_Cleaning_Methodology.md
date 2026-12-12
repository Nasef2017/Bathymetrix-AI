# Surface cleaning notes

Some workflows provide optional depth, slope or local-outlier checks. Review the masks and removed areas before accepting results. These checks cannot distinguish all real seabed features from errors. Use the controls actually exposed by the selected workflow and retain the original depth map. Independent validation remains necessary.


## Public workflow cleaning controls

The available controls depend on the selected public workflow. Review the actual parameters in the Toolbox or Studio instead of assuming all experimental filtering methods are registered as standalone tools.

- **Depth limits and positive-value removal:** restrict predictions according to the configured depth/elevation convention. Check the datum before removing values.
- **Slope filtering:** identifies cells exceeding the configured gradient threshold. Sharp natural seabed transitions and structures may also be flagged.
- **Median filtering:** reduces local extremes using neighbouring values; it can smooth legitimate seabed detail.
- **OSW clipping:** keeps predictions within the accepted optical mask. It does not validate the depth values inside the mask.

Compare raw and cleaned rasters on the same valid reference points. Report both error and retained coverage. A lower RMSE after removing cells does not necessarily represent a better map if important areas were removed. Preserve the original raster and record all cleaning settings. See [Key References](Key_References.md) and [Validation and limitations](Validation_and_Limitations.md).
