# Styles and labels

Style fields are optional. The metadata writer validates and stores only supplied properties (the ellipse builder also stores `angle_deg`). The adapters apply the defaults below when the stored document omits a style value.

## Geometry styling

All lengths in this table are CSS pixels, independent of data units. Colors are opaque six-digit sRGB hex strings (`#RRGGBB`); named colors, short hex and RGBA strings are not accepted. Alpha is separate.

| Property | Allowed values | Default |
| --- | --- | --- |
| `stroke_color` | RGB hex | `#0072B2` |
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

Exact marker area, dash spacing and anti-aliasing can vary by backend. Cross markers use strokes without a filled interior.

## Labels

Every geometry can have a nonempty `label`, and `text` requires one. Adapters display labels as literal plain text. A [frame override](schema.md#frame-definitions) can inherit the label and change individual properties of `style` and `label_style`.

| Label property | Allowed values | Default |
| --- | --- | --- |
| `color` | RGB hex | Geometry stroke color, or `#222222` for standalone text |
| `font_size` | Positive number, CSS pixels | 12 px |
| `offset` | Pair of finite CSS pixel values | Depends on placement |

An explicit `offset` replaces the default offset from the selected anchor. Positive values move the label to the right and up.

### Rules and bands

The anchor is the rule value or the band midpoint in stored units, at the selected edge of the visible frame. Set `frame_edge` and `side` independently in `label_style`.

| Property | Value | Vertical rule or band | Horizontal rule or band |
| --- | --- | --- | --- |
| `frame_edge` | `start` | Bottom edge | Left edge |
| `frame_edge` | `end` (default) | Top edge | Right edge |
| `side` | `negative` | Left of the anchor | Below the anchor |
| `side` | `positive` (default) | Right of the anchor | Above the anchor |

By default the label sits 4 CSS px inside the frame edge and 4 CSS px to the selected side of the anchor. Placement follows the displayed orientation, even on reversed axes.

![Label placements on a vertical rule and a horizontal band. Each pair reads frame_edge / side.](../assets/label-placement.svg)

### Annotations with a data anchor

For all other annotation types, set `label_style.position` to `top`, `bottom`, `left`, `right`, `top-left`, `top-right`, `bottom-left` or `bottom-right`. These are screen directions from the anchor. The label is centered along the anchor on any axis omitted from the position. Each selected direction has a default offset of 4 CSS px, plus half the nominal marker size for points.

| Geometry | Anchor | Offset when `position` is omitted (CSS px) |
| --- | --- | --- |
| Point | Marker center | Same as `top-right`: `4 + size / 2` right and up |
| Segment / arrow | End position | `(4, 4)` |
| Rectangle | Upper corner in stored coordinates | `(4, 4)` |
| Ellipse | Center | `(4, 4)` |
| Polygon | First vertex | `(4, 4)` |
| Polyline | Last vertex | `(4, 4)` |
| Text | `at` position | `(0, 0)` |

Labels stay above geometry, and their screen-space offsets stay constant on zooming.

## Example

```python
import xarray as xr
from xmarks import annotate, get_annotations

da = xr.DataArray([1., 2., 3.], dims="energy")
annotate(da).rule("energy", 1.5, label="Edge",
                  stroke_color="#D55E00", stroke_width=2,
                  stroke_dash="dashed",
                  label_style={"color": "#D55E00", "font_size": 14,
                               "side": "negative"})
annotate(da).point(("energy", "$value"), (2, 3), label="Peak",
                   label_style={"position": "bottom-left"})
assert get_annotations(da)["annotations"][0]["style"]["stroke_width"] == 2
```

## Backend unit mapping

Bokeh uses pixels for glyph sizes and line widths. Matplotlib converts CSS pixels to points at `px × 0.75` for stroke width, marker size, arrowhead size, label offset and font size.
