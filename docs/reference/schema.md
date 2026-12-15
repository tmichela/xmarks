# Annotation schema v1

The format is JSON, stored as a string in an xarray variable's `xmarks` attribute. The normative structural definition is the bundled [JSON Schema Draft 2020-12](../assets/xmarks-v1.schema.json). [Spectrum](../assets/xmarks-spectrum.json) and [image](../assets/xmarks-image.json) documents are also available as JSON.

This is a project-defined format. It is not a registered CF, NeXus, Vega-Lite or Plotly extension.

## Document envelope

```json
{
  "version": 1,
  "annotations": [
    {"type": "rule", "coord": "energy", "value": 9.5,
     "label": "Absorption edge", "id": "edge",
     "style": {"stroke_color": "#D55E00", "stroke_dash": "dashed"}}
  ]
}
```

The top-level object must contain exactly `version` (integer constant 1) and `annotations` (ordered array, possibly empty). Unknown properties are invalid throughout v1. Unknown types and versions are rejected by the package; the renderers report a validation error for incompatible documents and a skipped-annotation diagnostic for valid marks that cannot be displayed.

Every annotation includes a `type` discriminator and the type-specific geometry fields. Optional fields include `id`, `sel`, `label`, `label_style` and `style`. A text annotation requires `label` and does not accept `style`. IDs and plain-text labels are nonempty strings. A label style requires a label, which a frame override can inherit.

## Frame definitions

```json
{
  "version": 1,
  "annotations": [
    {"type": "rule", "coord": "x", "value": 10, "id": "ref",
     "label": "Reference", "style": {"stroke_color": "#D55E00"}},
    {"type": "rule", "coord": "x", "value": 12, "id": "ref",
     "sel": {"time": 20}},
    {"type": "point", "coords": ["x", "y"], "at": [{"track": "peak_x"}, 8]}
  ]
}
```

1. Match each optional `sel` object against the frame. It must contain at least one coordinate name and exact scalar label. All entries must match. Omitted coordinates are unrestricted.
2. Keep anonymous matches independently. Entries sharing an ID must have the same type and ordered axis references, with a unique selector per entry and at most one unrestricted definition.
3. For each ID, apply matching entries in order of increasing selector size, breaking ties in document order. Each entry supplies complete geometry. Inherit omitted labels and merge `style` and `label_style` by property, with later values taking precedence. Draw the result at the winning entry's position in the document.
4. Replace each `{"track": "name"}` in the winning geometry with the named coordinate's current scalar value, then validate the resulting geometry. A missing sample (`NaN` or `NaT`) omits the mark for that frame. See [frame selectors and tracks](coordinates.md#frame-selectors-and-tracks).

## Geometry vocabulary

`coord` refers to one named axis and `coords` is a pair of distinct references. A `position` is a pair of scalars in the order of `coords`. A scalar is a finite JSON number or a timezone-qualified RFC 3339 timestamp, as appropriate for the coordinate dtype. Geometry scalars may also use track references, including individual radii and angles. See [coordinate semantics](coordinates.md) for precise rules.

![Ten supported annotation primitives](../assets/primitives.svg)

### `rule`

A line at one coordinate value, spanning the visible frame along the other axis. Required fields: `coord`, `value`.

```json
{"type": "rule", "coord": "energy", "value": 9.5, "label": "Edge"}
```

A rule on `"$value"` marks a threshold of the measured quantity. It is vertical when its coordinate is displayed on x, horizontal when displayed on y.

### `band`

An interval spanning the visible frame along the other axis. Required fields: `coord`, `range` (two scalars in strictly increasing order).

```json
{"type": "band", "coord": "energy", "range": [9.3, 9.7], "label": "ROI"}
```

### `point`

A marker at one position. Required fields: `coords`, `at`.

```json
{"type": "point", "coords": ["x", "y"], "at": [128, 128], "style": {"marker": "cross"}}
```

### `segment`

A finite straight segment. Required fields: `coords`, `start`, `end`. Endpoints must differ.

```json
{"type": "segment", "coords": ["x", "y"], "start": [10, 20], "end": [40, 60]}
```

### `arrow`

A directed segment with an arrowhead at its end. Required fields: `coords`, `start`, `end`. Endpoints must differ. The arrowhead size is a screen-space style, not a length in the scientific coordinate system.

```json
{"type": "arrow", "coords": ["x", "y"], "start": [10, 20], "end": [40, 60], "style": {"head_size": 12}}
```

### `rectangle`

An axis-aligned rectangle. Required fields: `coords`, `bounds`. The bounds are `[lower_corner, upper_corner]`; each coordinate must strictly increase independently.

```json
{"type": "rectangle", "coords": ["x", "y"], "bounds": [[170, 45], [225, 85]]}
```

### `ellipse`

An ellipse with numeric axes. Required fields: `coords`, `center`, `radii`. The two radii are positive semiaxes, not diameters. Optional `angle_deg` defaults to 0; the builder writes it explicitly. Rotation is counterclockwise in the stored coordinate plane. A circle uses equal radii; `circle` is not a separate JSON type.

```json
{"type": "ellipse", "coords": ["x", "y"], "center": [128, 128], "radii": [45, 28], "angle_deg": 30}
```

### `polygon`

A closed, simple region. Required fields: `coords`, `vertices` (at least three positions, with at least three distinct vertices). No holes or self-intersections. Repeated vertices and overlapping edges are invalid, except that a repeated final closing vertex is accepted. Nonzero area is required.

```json
{"type": "polygon", "coords": ["x", "y"], "vertices": [[10, 20], [40, 20], [30, 60]]}
```

### `polyline`

An open connected path. Required fields: `coords`, `vertices` (at least two positions). Adjacent vertices must differ. A path is not automatically closed and can intersect itself.

```json
{"type": "polyline", "coords": ["x", "y"], "vertices": [[10, 20], [40, 20], [30, 60]]}
```

### `text`

A standalone text annotation. Required fields: `coords`, `at`, `label`. Only `label_style` is used for appearance.

```json
{"type": "text", "coords": ["x", "y"], "at": [10, 20], "label": "Detector A"}
```

## Validation beyond JSON Schema

The Python implementation rejects nonfinite JSON numbers, duplicate object keys when decoding JSON, unsupported value types, invalid RFC 3339 timestamps, duplicate ID and selector combinations, degenerate geometry, mixed coordinate representations within a geometry column and unsupported coordinate dtypes. Coordinate existence and dtype checks require the xarray object. Geometry ordering uses exact rational comparisons, including UTC timestamp ordering. Input floats retain their original precision limits.

Bounds relative to the sampled coordinate extent are deliberately not validated. Nonmonotonic and multidimensional auxiliary coordinates may pass validation, but a renderer must determine whether they can serve as displayed axes. The metadata API does not transform coordinate units or verify physical compatibility between axes.

## Versioning

The current xmarks format uses `"version": 1`. Older v1 readers may reject selectors, shared IDs and track references. To export a single frame for such a reader, use `resolve_annotations(frame)` to obtain a document with concrete geometry.
