# Styles and labels

Style fields are optional. The metadata writer validates and stores only supplied properties (the ellipse builder also stores `angle_deg`). Defaults below describe the intended rendering contract, not values inserted into JSON.

## Geometry styling

All lengths in this table are CSS pixels, independent of data units. Colors are opaque six-digit sRGB hex strings (`#RRGGBB`); named colors, short hex and RGBA strings are not accepted. Alpha is separate.

| Property | Allowed values | Proposed default |
| --- | --- | --- |
| `stroke_color` | RGB hex | Theme accent |
| `stroke_width` | Finite number ≥ 0 | 1.5 px |
| `stroke_dash` | `solid`, `dashed`, `dotted`, `dashdot` | `solid` |
| `stroke_opacity` | Number in [0, 1] | 1 |
| `fill_color` | RGB hex | Stroke color |
| `fill_opacity` | Number in [0, 1] | Band: 0.15; point: 1; other regions: 0 |
| `marker` | `circle`, `square`, `triangle`, `diamond`, `cross` | `circle` |
| `size` | Positive number | 8 px nominal marker size |
| `head_size` | Positive number | 10 px nominal arrowhead size |

### Allowed properties by geometry

| Geometry | Stroke properties | Fill properties | Additional |
| --- | --- | --- | --- |
| `rule`, `segment`, `polyline` | Yes | No | — |
| `band`, `rectangle`, `ellipse`, `polygon` | Yes | Yes | — |
| `point` | Yes | Yes | `marker`, `size` |
| `arrow` | Yes | No | `head_size` |
| `text` | No | No | `label_style` only |

A backend may not support every aesthetic combination exactly (for example dashed marker outlines). The schema accepts the combinations listed above; an adapter should document supported approximations. The meaning of the geometry must remain unchanged.

## Labels

Every geometry can have an optional nonempty `label`; `text` requires one. Render labels as literal text, never as HTML or executable markup. `label_style` is allowed only with a label.

| Label property | Allowed values | Proposed default |
| --- | --- | --- |
| `color` | RGB hex | Stroke color or theme foreground for standalone text |
| `font_size` | Positive number, CSS pixels | 12 px |
| `offset` | Pair of finite CSS pixel values | Renderer-defined offset appropriate to geometry |

Offsets are relative to the default anchor, positive to the right and **up**. A renderer using a downward-increasing screen coordinate must invert the second component. An explicit offset replaces, rather than adds to, the default offset.

### Label anchors

| Geometry | Anchor |
| --- | --- |
| Rule | At the reference value, near the top edge (vertical) or right edge (horizontal) of the visible frame |
| Band | Interval midpoint, near the corresponding frame edge |
| Point | Marker position |
| Segment / arrow | End position |
| Rectangle | Upper corner in stored coordinates |
| Ellipse | Center |
| Polygon | First vertex |
| Polyline | Last vertex |
| Text | `at` position |

Alignment, clipping, collision avoidance, and default offsets are renderer decisions. Labels stay above geometry. A label offset should not change on zooming because it is a screen-space quantity.

## Example

```python
import xarray as xr
from xarray_plot_annotations import annotate, get_annotations

da = xr.DataArray([1., 2., 3.], dims="energy")
annotate(da).rule("energy", 1.5, label="Edge",
                  stroke_color="#D55E00", stroke_width=2,
                  stroke_dash="dashed",
                  label_style={"color": "#D55E00", "font_size": 14,
                               "offset": [6, -6]})
assert get_annotations(da)["annotations"][0]["style"]["stroke_width"] == 2
```

## Backend unit mapping

Bokeh generally uses pixels for glyph sizes and line widths; font sizes may need an explicit CSS size string. Matplotlib uses points for many sizes, so 1 CSS pixel corresponds to 0.75 points under the conventional 96 CSS px/inch and 72 pt/inch mapping. Scatter marker areas are in points squared, not a diameter. Use a consistent marker shape and size convention and test at different DPI. Exact marker area, dash spacing and anti-aliasing are not guaranteed to match between backends.
