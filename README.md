# xarray-plot-annotations

A small standalone Python package for backend-independent scientific plot annotations. Stores versioned JSON in `DataArray.attrs["plot_annotations"]`, preserving annotations alongside NetCDF/HDF5 data without a plotting-library dependency.

**Status:** 0.1.1 implements annotation creation, management and validation. Rendering adapters are planned, not implemented. The bundled v1 schema is a project-defined convention, not a CF or NeXus standard.

## Installation

Python 3.10+; dependencies: xarray, NumPy and jsonschema. From the source directory:

```sh
python -m pip install .
```

To build and install a wheel from the same directory, run:

```sh
python -m pip wheel --no-deps --wheel-dir dist .
python -m pip install dist/xarray_plot_annotations-0.1.1-py3-none-any.whl
```

## Quick start

```python
import numpy as np
import xarray as xr
from xarray_plot_annotations import annotate, get_annotations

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

![Illustration of the intended rendering](docs/assets/spectrum.svg)

*Illustration of the proposed rendering; the current package stores metadata only.*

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

Start with the [documentation home](docs/index.md) or [getting started](docs/getting-started.md). The documentation includes tutorials for [spectra and time series](docs/tutorials/spectra.md), [images and ROIs](docs/tutorials/images.md), [persistence](docs/tutorials/persistence.md) and [editing](docs/tutorials/editing.md), a complete [API reference](docs/reference/api.md), [JSON schema](docs/reference/schema.md), [coordinate semantics](docs/reference/coordinates.md), [styles and labels](docs/reference/styles.md), [rendering contract](docs/reference/rendering.md) and [FAQ](docs/faq.md).

To serve or build the MkDocs site locally:

```sh
python -m pip install -e '.[docs]'
mkdocs serve
# Or build a static site:
mkdocs build --strict
```

The [machine-readable schema](src/xarray_plot_annotations/plot-annotations-v1.schema.json) is also installed with the library and available from `schema()`.

## Next development steps

1. **Shared renderer infrastructure** — coordinate resolution, data/display conversions, common geometry and styling, diagnostics and lifecycle management.
2. **Bokeh adapter** — optional `renderers.bokeh` module for all primitives, labels, correct layering and no autoscale interference. Keep annotations separate from rasterization.
3. **HoloViews / Panel integration** — optional plot hook or adapter, with dynamic updates, slice-aware visibility, rasterized plots and idempotent annotation lifecycle.
4. **Matplotlib adapter** — optional `renderers.matplotlib` module with equivalent geometry, CSS-pixel style conversion, headless rendering and vector export tests.
5. **Integration and release** — add CI, version compatibility tests and a rendered example gallery; integrate with consumers such as DAMNIT/Tinmad; choose a license and publish the package and documentation.

The planned API could be `render_annotations(figure, data, x="energy", y="$value")`. This function and the `renderers` modules do not exist yet. All plotting dependencies should remain optional. See the [detailed roadmap](docs/development/roadmap.md) for acceptance criteria and deferred features, and the [rendering contract](docs/reference/rendering.md) for backend mappings.

## Development

```sh
python -m pip install -e '.[test,docs]'
python -m pytest
mkdocs build --strict
```

The suite covers the annotation API, semantic validation, JSON persistence, Dataset isolation, NetCDF round trips and documentation consistency. Tests for optional NetCDF engines skip if the engine is unavailable. See the [developer guide](docs/development/contributing.md).

No license has been assigned to this draft; select the appropriate license before publishing.
