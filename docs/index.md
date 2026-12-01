# xarray-plot-annotations

**Version 0.1.1 · Annotation format v1**

Keep scientific plot annotations with the data they describe. Add reference lines, thresholds, regions of interest, markers, arrows and labels to an `xarray.DataArray` or a data variable in an `xarray.Dataset`, and persist them as ordinary NetCDF attributes.

```python
import xarray as xr
from xarray_plot_annotations import annotate, get_annotations

spectrum = xr.DataArray([0.2, 1.0, 0.3], dims="energy",
                        coords={"energy": [9.0, 9.5, 10.0]})
annotate(spectrum).rule("energy", 9.5, label="Absorption edge")
assert get_annotations(spectrum)["annotations"][0]["value"] == 9.5
```

The library stores a versioned JSON document in the variable's `plot_annotations` attribute. It validates metadata, not plots. It does not import Panel, HoloViews, Bokeh or Matplotlib and does not change scientific data, coordinates or dimensions.

The format is a project-defined convention, not a standardized CF or NeXus annotation extension. The [JSON Schema](assets/plot-annotations-v1.schema.json) is machine-readable and can be consumed independently of Python.

## Where to start

| Goal | Documentation |
| --- | --- |
| Install and create your first annotations | [Getting started](getting-started.md) |
| Thresholds, bands and peaks | [Spectra and time series](tutorials/spectra.md) |
| Circles, masks and detector regions | [Images and regions of interest](tutorials/images.md) |
| Store metadata alongside data | [Datasets and persistence](tutorials/persistence.md) |
| Read, edit or validate documents | [Editing and validating](tutorials/editing.md) |
| Find a function or its arguments | [Python API](reference/api.md) |
| Implement a consumer in another language | [Schema](reference/schema.md) and [coordinates](reference/coordinates.md) |
| Implement a plotting adapter | [Rendering contract](reference/rendering.md) |
| Contribute | [Developer guide](development/contributing.md) and [roadmap](development/roadmap.md) |

## Scope

The package implements the metadata API and validation today. Rendering adapters and interactive editing are planned, not implemented. Existing `xarray.plot()` and hvPlot calls will not automatically display these annotations. See [limitations and FAQ](faq.md).
