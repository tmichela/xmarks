# Python API reference

Import the metadata API below from `xmarks`. It works without installing a plotting library.

To display the stored annotations, use an optional [plotting adapter](rendering.md).

## Types and constants

| Public name | Description |
| --- | --- |
| `ATTR_NAME` | The string `"xmarks"`, used as the variable attribute key. |
| `VERSION` | The integer `1`, identifying the document format (not the Python package release). |
| `AnnotationError` | A `ValueError` subclass for invalid metadata, geometry, coordinates or variable selection. |
| `Annotator` | The fluent builder class. |

In the signatures below, `obj` is an `xarray.DataArray` or an `xarray.Dataset`. Dataset inputs require the keyword `variable` to name an existing data variable; do not pass it for a DataArray. Other object types raise `TypeError`.

## Top-level functions

### `annotate(obj, *, variable=None) -> Annotator`

Construct a builder targeting a DataArray or one Dataset variable. Construction checks the target but does not write metadata. The builder does not create a copy of the object.

### `get_annotations(obj, *, variable=None, validate_coords=False) -> dict`

Return a detached, normalized v1 document. When the attribute is missing, return `{"version": 1, "annotations": []}`. Raise `AnnotationError` on malformed JSON, unsupported versions, invalid fields or intrinsic geometry. If `validate_coords=True`, also validate coordinate names and dtypes against the target.

The result includes all stored definitions, even when called on a single slice. Use this document for edits that must preserve other frames.

### `resolve_annotations(obj, *, variable=None) -> dict`

Return a detached v1 document for a single frame, with selectors removed, matching overrides applied and track references replaced by concrete values. Pass a slice such as `cube.sel(time=20)`. This function needs no plotting backend and does not check which axes are displayed.

Nonmatching marks and marks with missing track samples (`NaN` or `NaT`) are omitted. A missing or nonscalar coordinate needed to resolve a frame, or invalid geometry after substitution, raises `AnnotationError`. The [plotting adapters](rendering.md#frame-updates) report these failures per mark.

### `track(name) -> dict`

Return a geometry reference such as `{"track": "peak_x"}`. The named xarray coordinate supplies one scalar per frame. Use a track wherever a geometry scalar is expected, including individual components of positions, bounds, vertices, radii and angles. For example, `point(("x", "y"), (track("peak_x"), 8))` follows a moving peak along x. See the [image stack tutorial](../tutorials/images.md#image-stacks).

### `set_annotations(obj, document, *, variable=None) -> None`

Replace the attribute with compact, ASCII-escaped JSON. Accept a mapping containing `version` and `annotations`. Normalize supported NumPy and Python scalar/container values, then validate structure, geometry and target coordinates. A failed operation leaves the original attribute untouched. Existing corrupt metadata can be replaced without decoding it first.

### `validate_annotations(document, obj=None, *, variable=None) -> None`

Validate without mutating either argument. With no `obj`, check document structure and intrinsic semantics. With `obj`, additionally check coordinate existence and dtypes. A `variable` without an object is invalid. Raise `AnnotationError` on invalid annotations. The input mapping need not be modified or converted by the caller.

### `clear_annotations(obj, *, variable=None) -> None`

Remove the entire attribute if present, even if it contains invalid JSON. It is safe to call when there are no annotations.

### `schema() -> dict`

Return an independent copy of the bundled JSON Schema Draft 2020-12 document. Edits to the returned dictionary do not change the library's validator.

## `Annotator`

Construct directly with `Annotator(obj, *, variable=None)` or use `annotate(obj, variable=...)`. All mutation methods return the same builder, enabling chaining. Each successful call commits independently; the builder always reads the current metadata rather than holding an annotation snapshot.

### Document management

| Member | Description |
| --- | --- |
| `.document` | Property returning a detached document; coordinate checking is not performed on reads. |
| `.add(annotation)` | Append one raw mapping conforming to the schema. |
| `.extend(annotations)` | Append a sequence of raw mappings in one atomic operation. |
| `.remove(id, *, sel=None)` | Remove all definitions with that ID. Supply `sel` to remove only the definition with that exact selector. Raises `KeyError` if absent and `AnnotationError` for invalid input. |
| `.clear()` | Remove all metadata, including corrupt metadata. |

`add`, `extend` and `remove` check the full resulting document against the current array before writing.

### Geometry methods

In these signatures, `coord` is one coordinate name; `coords` is a sequence of two distinct coordinate names. Positions are pairs in `coords` order. Numeric and temporal coordinate rules are described in [coordinate semantics](coordinates.md).

| Method signature | Meaning |
| --- | --- |
| `rule(coord, value, **options)` | Full-frame reference line. |
| `band(coord, range, **options)` | Full-frame band; `range=(lower, upper)`. |
| `point(coords, at, **options)` | A single marker at a position. |
| `segment(coords, start, end, **options)` | Finite line between distinct endpoints. |
| `arrow(coords, start, end, **options)` | Directed segment with a head at `end`. |
| `rectangle(coords, bounds, **options)` | Axis-aligned region; `bounds=(lower_corner, upper_corner)`. |
| `ellipse(coords, center, radii, angle_deg=0, **options)` | Ellipse, with positive semiaxes and data-plane rotation in degrees. |
| `circle(coords, center, radius, **options)` | Convenience method; writes an ellipse with equal radii. |
| `polygon(coords, vertices, **options)` | Simple closed polygon with at least three distinct vertices. |
| `polyline(coords, vertices, **options)` | Open path with at least two vertices. |
| `text(coords, at, label, *, id=None, label_style=None, sel=None)` | Standalone nonempty plain-text label. |

Every geometry method accepts `id` and `sel`. For `text`, supply the label as a required argument and style it with `label_style`. The other methods accept the following options.

| Keyword | Type and behaviour |
| --- | --- |
| `id` | Optional nonempty string, unique per selector. Reuse an ID with a different selector to override a mark on particular frames. |
| `sel` | Optional nonempty mapping of coordinate names to exact scalar labels. All entries must match. Omit for a mark shared across frames. |
| `label` | Optional nonempty plain-text string. |
| `style` | Optional mapping of geometry-specific style keys. |
| `label_style` | Optional mapping of label styling. Requires a label, which an override can inherit. |
| Style keywords | Individual geometry-specific keys, merged into `style`. Duplicate keys across the two forms raise `AnnotationError`. |

See [frame definitions](schema.md#frame-definitions) for precedence and [styles and labels](styles.md) for allowed keys, ranges and defaults.

## Example: the two styling forms

```python
import xarray as xr
from xmarks import annotate

da = xr.DataArray([1., 2., 3.], dims="x")
(annotate(da)
 .rule("x", 1, label="Reference", style={"stroke_color": "#D55E00"},
       stroke_width=2, label_style={"offset": [6, -6]})
 .text(("x", "$value"), (2, 3), "Maximum", label_style={"font_size": 14}))
```

## Error handling and mutation guarantees

`AnnotationError` indicates validation failure. `TypeError` may also occur when a function is called with an unsupported object or incorrect Python arguments. `remove` uses `KeyError` for a missing ID. The package does not synchronize concurrent metadata writes. A failed validation does not change the prior attribute, but a sequence of already completed method calls is not rolled back.

Array values, dimensions, coordinates and unrelated attributes are not modified. Coordinate dtype validation uses metadata and does not compute lazy scientific data. Annotation documents themselves are small in-memory structures; use `extend` for batches to avoid repeatedly validating a growing document.
