<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://tmichela.github.io/xmarks/assets/xmarks-logo-dark.svg">
    <img src="https://tmichela.github.io/xmarks/assets/xmarks-logo.svg" alt="xmarks" width="252" height="56">
  </picture>
</h1>

A small standalone Python package for backend-independent scientific plot annotations. Stores versioned JSON in `DataArray.attrs["xmarks"]`, preserving annotations alongside NetCDF/HDF5 data without a plotting-library dependency.

Optional adapters render annotations on existing Bokeh, Matplotlib, and HoloViews plots. The bundled v1 schema follows a project-defined convention.

## Installation

Use Python 3.11 or later and install xmarks from PyPI.

```sh
python -m pip install xmarks
```

pip also installs xarray, NumPy and jsonschema.

## Quick start

```python
import numpy as np
import xarray as xr
from xmarks import annotate, get_annotations

energy = np.linspace(8, 12, 400)
spectrum = xr.DataArray(
    np.exp(-((energy - 9.5) / 0.3)**2),
    dims="energy", coords={"energy": energy}, name="intensity",
)
spectrum.energy.attrs["units"] = "keV"

(annotate(spectrum)
 .rule("energy", 9.5, label="Absorption edge", id="edge",
       stroke_color="#D55E00", stroke_dash="dashed")
 .band("energy", (9.3, 9.7), label="Integration region",
       fill_color="#0072B2", fill_opacity=0.15)
 .rule("$value", 0.8, label="Threshold"))

print(get_annotations(spectrum))
```

The builder modifies attributes in place and returns itself for chaining. Data and coordinates are unchanged. Coordinates are referenced by name; `$value` identifies the owning variable's values. Geometry follows the displayed axes rather than assuming an x/y orientation.

### Render on an existing plot

Install a renderer with `python -m pip install 'xmarks[matplotlib]'`, then add the annotations to the axes that hold your scientific plot.

```python
# Requires matplotlib
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from xmarks.renderers.matplotlib import render_annotations

fig = Figure()
FigureCanvasAgg(fig)
ax = fig.subplots()
spectrum.plot.line(ax=ax)
layer = render_annotations(ax, spectrum)
assert not layer.skipped
fig.savefig("annotated-spectrum.svg")
```

![Gallery of all ten annotation primitives rendered over a detector image](https://tmichela.github.io/xmarks/assets/annotation-gallery.svg)

See the [rendering tutorial](https://tmichela.github.io/xmarks/tutorials/rendering/) for Bokeh and HoloViews examples and the gallery generator.

### Images and Datasets

```python
image = xr.DataArray(np.zeros((256, 256)), dims=("y", "x"), name="image")
(annotate(image)
 .point(("x", "y"), (128, 128), label="Beam center", marker="cross")
 .ellipse(("x", "y"), (128, 128), (45, 28), angle_deg=30)
 .rectangle(("x", "y"), ((170, 45), (225, 85)), label="Background ROI"))

ds = xr.Dataset({"spectrum": spectrum, "image": image})
annotate(ds, variable="image").circle(("x", "y"), (128, 128), 25)
```

### Image stacks

Annotate the whole stack once. Here the reference line sits at x=10 on every frame except time 20, where it moves to x=12 and keeps its label. The point follows a measured position.

```python
import numpy as np
import xarray as xr
from xmarks import annotate, resolve_annotations, track

cube = xr.DataArray(
    np.zeros((3, 32, 32)), dims=("time", "y", "x"),
    coords={"time": [10, 20, 30], "peak_x": ("time", [14, 17, 19])},
)
(annotate(cube)
 .rule("x", 10, id="ref", label="Reference")
 .rule("x", 12, id="ref", sel={"time": 20})
 .point(("x", "y"), (track("peak_x"), 8)))

frame = cube.sel(time=20)
reference, peak = resolve_annotations(frame)["annotations"]
assert reference["value"] == 12 and peak["at"] == [17, 8]
```

Pass the slice directly to `render_annotations`. See [image stacks](https://tmichela.github.io/xmarks/tutorials/images/#image-stacks) for frame-specific marks, missing samples and layer updates.

### Save to NetCDF/HDF5

```python
# Requires h5netcdf and h5py, separately installed.
# mode="a" may replace variables in an existing group; use a fresh group.
image = ds.image
image.to_netcdf("results.h5", group="image", engine="h5netcdf", mode="a")
with xr.open_dataarray("results.h5", group="image", engine="h5netcdf") as restored:
    document = get_annotations(restored, validate_coords=True)
```

All metadata is stored as a normal JSON string attribute. No custom file I/O or pickled objects are required.

## Supported annotations

`rule`, `band`, `point`, `segment`, `arrow`, `rectangle`, `ellipse`, `polygon`, `polyline`, `text`, plus a `circle` convenience method. Numeric, datetime64 and timedelta64 coordinates are supported (ellipses require numeric axes). Each type has optional geometry styling and labels as appropriate.

## Documentation

Start with the [documentation home](https://tmichela.github.io/xmarks/) or [getting started](https://tmichela.github.io/xmarks/getting-started/). The documentation includes tutorials for [spectra and time series](https://tmichela.github.io/xmarks/tutorials/spectra/), [images and ROIs](https://tmichela.github.io/xmarks/tutorials/images/), [persistence](https://tmichela.github.io/xmarks/tutorials/persistence/) and [editing](https://tmichela.github.io/xmarks/tutorials/editing/), a complete [API reference](https://tmichela.github.io/xmarks/reference/api/), [JSON schema](https://tmichela.github.io/xmarks/reference/schema/), [coordinate semantics](https://tmichela.github.io/xmarks/reference/coordinates/), [styles and labels](https://tmichela.github.io/xmarks/reference/styles/), [rendering adapters](https://tmichela.github.io/xmarks/reference/rendering/) and [FAQ](https://tmichela.github.io/xmarks/faq/).

To serve or build the MkDocs site locally:

```sh
python -m pip install -e '.[docs]'
mkdocs serve
# Or build a static site:
mkdocs build --strict
```

The [machine-readable schema](https://tmichela.github.io/xmarks/assets/xmarks-v1.schema.json) is also installed with the library and available from `schema()`.

## Development

```sh
python -m pip install -e '.[test,docs]'
python -m pytest
mkdocs build --strict
```

The suite covers annotation metadata, NetCDF round trips, renderer behavior and documentation consistency. Tests for optional NetCDF engines skip if the engine is unavailable. See the [developer guide](https://tmichela.github.io/xmarks/development/contributing/).
