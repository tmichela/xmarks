# Development roadmap

xmarks defines a v1 annotation format and provides metadata management, validation and optional Bokeh, Matplotlib, and HoloViews rendering. See the [rendering reference](../reference/rendering.md) for the adapter API and supported plotting library versions.

## Consumer integration

- Exercise native, rasterized and dynamic plots in applications such as DAMNIT and Tinmad with the same v1 metadata stored alongside xarray data.
- Use application plots to verify coordinate mappings, units, and diagnostics with the plotting-library versions those applications deploy.
- Keep the rendered examples and compatibility coverage current as supported plotting libraries change.

## Deferred features

Interactive annotation editing, categorical coordinate semantics, range selectors, coordinate-unit metadata, arbitrary coordinate systems, conditional expressions and additional schema versions are outside the current scope. Use [coordinate tracks](../tutorials/images.md#image-stacks) for changing positions. Store dense masks, fitted curves and measured contours as scientific data variables.
