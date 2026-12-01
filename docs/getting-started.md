# Getting started

## Installation

Use Python 3.10 or later. From the extracted source distribution:

```sh
python -m pip install .
```

For an editable development installation, use `python -m pip install -e .`. If you have the wheel, install it with `python -m pip install xarray_plot_annotations-0.1.1-py3-none-any.whl`. No public package index publication is assumed.

Runtime dependencies are NumPy, xarray and jsonschema (4.18 or later). To write HDF5-backed NetCDF files, install `h5netcdf` and `h5py` separately. No plotting libraries are needed.

## Create a first annotation

```python
import json
import numpy as np
import xarray as xr
from xarray_plot_annotations import annotate, get_annotations, ATTR_NAME

energy = np.linspace(8, 12, 400)
da = xr.DataArray(
    np.exp(-((energy - 9.5) / 0.3)**2),
    dims="energy",
    coords={"energy": energy},
    name="intensity",
)
da.energy.attrs["units"] = "keV"

builder = annotate(da)
builder.rule("energy", 9.5, label="Absorption edge", id="edge")
print(json.dumps(get_annotations(da), indent=2))
assert isinstance(da.attrs[ATTR_NAME], str)
```

The stored document, shown here formatted for readability, is:

```json
{
  "version": 1,
  "annotations": [
    {"type": "rule", "coord": "energy", "value": 9.5,
     "id": "edge", "label": "Absorption edge"}
  ]
}
```

The rule marks energy 9.5 in the coordinate's native units (keV), regardless of whether energy is on the x or y axis of the eventual plot. `get_annotations` returns a detached dictionary, while the actual attribute contains JSON text.

## Chain methods

Continue with the same `da`:

```python
(annotate(da)
 .band("energy", (9.3, 9.7), fill_opacity=0.15)
 .rule("$value", 0.8, label="Threshold")
 .point(("energy", "$value"), (9.5, 1.0), marker="cross"))
assert len(get_annotations(da)["annotations"]) == 4
```

Each method commits its changes immediately and returns the builder, not the DataArray. To annotate an analysis result and return it, use:

```python
def analysis_result():
    result = xr.DataArray([1., 2., 3.], dims="x")
    annotate(result).rule("x", 1, label="Reference")
    return result

assert isinstance(analysis_result(), xr.DataArray)
```

If you do not want to alter the original metadata, call `da.copy()` first. For large/lazy arrays, a shallow copy (`deep=False`) can share data while providing separate variable attributes; do not mutate shared array values unintentionally.

## Next

Explore [spectra](tutorials/spectra.md), [images](tutorials/images.md), and [persistence](tutorials/persistence.md). The [API reference](reference/api.md) lists every public function and annotation method. The package does not draw the overlays yet; see the [roadmap](development/roadmap.md).
