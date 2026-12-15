# Editing and validating

## Inspect and replace metadata

```python
import xarray as xr
from xmarks import (
    AnnotationError, annotate, get_annotations, set_annotations,
    validate_annotations, clear_annotations, schema,
)

da = xr.DataArray([1., 2., 3.], dims="x")
annotate(da).rule("x", 1, id="edge", label="Reference")
doc = get_annotations(da)
doc["annotations"][0]["label"] = "Updated reference"
assert get_annotations(da)["annotations"][0]["label"] == "Reference"
validate_annotations(doc, da)
set_annotations(da, doc)
assert get_annotations(da)["annotations"][0]["label"] == "Updated reference"
```

The dictionary is detached. `validate_annotations` returns `None` on success; it does not write anything. `set_annotations` normalizes values, checks the entire document and replaces the attribute only on success.

## Append raw annotations, remove and clear

```python
builder = annotate(da)
builder.add({"type": "rule", "coord": "$value", "value": 2.5})
builder.extend([
    {"type": "band", "coord": "x", "range": [0, 1]},
    {"type": "point", "coords": ["x", "$value"], "at": [2, 3]},
])
builder.remove("edge")
assert len(builder.document["annotations"]) == 3
```

`remove` operates on an explicit ID and raises `KeyError` if absent. On an [image stack](images.md#image-stacks), `builder.remove("edge", sel={"time": 20})` removes only the override at time 20, restoring the shared rule if one exists. `builder.remove("edge")` removes the entire series. For annotations with no ID, edit the detached document and save it again.

`clear_annotations(da)` or `builder.clear()` removes the entire attribute, including malformed metadata. Reading absent metadata returns `{"version": 1, "annotations": []}`.

## Atomic edits

Each individual builder method commits immediately. A chain is not a transaction. Use `extend` or `set_annotations` for atomic multi-annotation updates. Invalid updates leave the existing JSON string unchanged.

```python
before = da.attrs["xmarks"]
try:
    builder.extend([
        {"type": "rule", "coord": "x", "value": 1},
        {"type": "rule", "coord": "missing", "value": 2},
    ])
except AnnotationError as exc:
    print(exc)
else:
    raise AssertionError("Expected an invalid coordinate error")
assert da.attrs["xmarks"] == before
```

## Structural versus coordinate validation

JSON Schema checks the document shape, allowed fields, types and bounds on styling. Additional semantic validation checks finiteness, timestamps, IDs, compatible geometry, and optionally the array's coordinates and dtypes.

```python
validate_annotations(builder.document)      # structure and intrinsic geometry
validate_annotations(builder.document, da)  # additionally resolve coordinate names/types
```

By default, `get_annotations` performs intrinsic validation but does not require the coordinates to exist. This allows retained metadata to be read after slicing. Writes validate against the current array, so stale annotations must first be edited or removed. `set_annotations` can replace corrupt metadata with a valid document without reading it first.

## Validate JSON with another client

```python
from jsonschema import Draft202012Validator
validator = Draft202012Validator(schema())
validator.validate(builder.document)
clear_annotations(da)
assert get_annotations(da) == {"version": 1, "annotations": []}
```

A standalone JSON Schema validator is not sufficient for semantic validation. For example, it cannot know whether an xarray coordinate exists or whether a polygon intersects itself. See [schema](../reference/schema.md) and [coordinate semantics](../reference/coordinates.md).
