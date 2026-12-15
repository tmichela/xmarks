# Datasets and persistence

## One annotated variable at a time

For an `xr.Dataset`, pass `variable=` to specify a data variable. Metadata is stored on that variable, never on the Dataset's global attributes.

```python
import numpy as np
import xarray as xr
from xmarks import annotate, get_annotations, ATTR_NAME

spectrum = xr.DataArray([0.2, 1.0, 0.3], dims="energy",
                        coords={"energy": [9., 9.5, 10.]}, name="spectrum")
image = xr.DataArray(np.zeros((64, 64)), dims=("y", "x"), name="image")
ds = xr.Dataset({"spectrum": spectrum, "image": image})
annotate(ds, variable="spectrum").rule("energy", 9.5, label="Peak")
annotate(ds, variable="image").circle(("x", "y"), (32, 32), 10)
assert ATTR_NAME not in ds.attrs
assert get_annotations(ds, variable="image") == get_annotations(ds.image)
```

The `variable` argument applies to all public functions that accept an xarray object. It is required for a Dataset, invalid for a DataArray, and must select a data variable rather than a coordinate.

## NetCDF3 round trip

For a small portable example install `scipy`. The package does not manage files itself.

```python
# Requires scipy.
spectrum = ds.spectrum
spectrum.to_netcdf("spectrum.nc", engine="scipy")
with xr.open_dataarray("spectrum.nc", engine="scipy") as restored:
    assert get_annotations(restored, validate_coords=True) == get_annotations(spectrum)
```

## NetCDF4-compatible groups inside HDF5

Start with the annotated Dataset `ds` from the first example and install `h5netcdf` and `h5py`. Each group stores one variable and its annotations. Use a fresh file for this example. When working with existing HDF5 groups, check that their structure is compatible with the selected NetCDF engine.

```python
# Requires h5netcdf and h5py.
ds.image.to_netcdf("results.h5", engine="h5netcdf", group="results/image", mode="w")
ds.spectrum.to_netcdf("results.h5", engine="h5netcdf", group="results/spectrum", mode="a")
for name in ("image", "spectrum"):
    with xr.open_dataarray("results.h5", engine="h5netcdf", group=f"results/{name}") as restored:
        assert get_annotations(restored, validate_coords=True) == get_annotations(ds[name])
```

`mode="w"` replaces the file. Do not use it on an existing experimental HDF5 file unless replacement is intended. Use `mode="a"` carefully: appending to an existing group is not an atomic metadata-only update and can overwrite existing variables. Neither xarray nor this library provides concurrent-write synchronization here.

To persist a whole Dataset, use `ds.to_netcdf(...)` and `xr.open_dataset(...)`; annotations remain on individual variables. Use `xr.open_dataarray` only for files/groups representing a single DataArray.

## Storage representation

`attrs["xmarks"]` is a compact JSON string, ASCII-escaped for compatibility with NetCDF attribute encodings. Unicode labels round-trip through JSON decoding. The document stores frame selectors and references to tracked geometry alongside the other annotation fields.

For [image stacks](images.md#image-stacks), save the full array with its coordinates. Track samples live in ordinary xarray coordinates, so the JSON size stays constant as the track grows. After reopening the file, use `resolve_annotations(restored.sel(time=20))` to inspect one frame or `get_annotations(restored)` to read all definitions.

HDF5 readers can access the attribute directly on the relevant data-variable dataset. JSON-only clients can use the [schema](../reference/schema.md) without importing the Python library. They must still implement semantic validation and coordinate resolution if needed.

## Slicing, transformations and stale metadata

Xarray operations may preserve or discard attributes according to the operation and `keep_attrs` setting. Preserved attributes are not automatically transformed when coordinates are renamed, sliced away, converted into different units or rescaled. Read with `get_annotations(obj, validate_coords=True)` to catch unresolved coordinates and incompatible dtypes. A numeric unit change may not be detectable; update its geometry yourself. See [editing and validating](editing.md).
