# Rendering contract (planned)

The metadata package does not draw annotations. This page defines the proposed contract for future adapters for Panel/HoloViews/Bokeh and Matplotlib. The mappings below are implementation guidance, not tested integration guarantees.

## Rendering pipeline

1. Read and validate the metadata using `get_annotations` without coordinate checking if slicing may have removed axes.
2. Resolve the actual displayed Cartesian axes and their data conversions. Match annotation references by name, including `$value` for a plotted measured quantity, not by axis label or array dimension order.
3. For each annotation, resolve its coordinates to the current view. Skip valid annotations whose coordinates are absent, incompatible or not displayed. Report malformed metadata and unsupported versions explicitly; do not silently interpret them as v1.
4. Draw the scientific plot, native or rasterized. Apply annotations separately as vector geometry in data coordinates. Render full-axis rules and bands relative to the visible plot frame along their other axis.
5. Draw labels above the geometries, applying screen-space offsets from the [style reference](styles.md).
6. On updates, replace or update the previous annotation layer without accumulating duplicate artists or renderers.

## Behaviour

| Requirement | Expected behaviour |
| --- | --- |
| Autoscaling | Annotation extents do not change the scientific data ranges. |
| Zoom and pan | Geometry remains attached to data coordinates; rules/bands span the new visible frame. |
| Axis swapping and reversal | Transform the annotation geometry with the displayed axes, without changing stored metadata. |
| Rasterization | Rasterize data only; keep annotations vector-based. |
| Drawing order | Later annotation geometries above earlier ones; labels above geometry. |
| Missing axes | Skip affected annotations, leaving their stored metadata intact. |
| Slices | Display an annotation in every compatible slice in v1. |
| Nonlinear axes | Apply the same transformations as the data; document any approximation or unsupported geometry. |
| Styling | Apply supported styles and defaults, documenting backend-specific approximations. |
| Labels | Literal text, not HTML or arbitrary executable code. |

## Backend mapping

| Type | HoloViews elements or hook | Bokeh | Matplotlib |
| --- | --- | --- | --- |
| `rule` | `VLine` / `HLine` | `Span` | `axvline` / `axhline` |
| `band` | `VSpan` / `HSpan` | `BoxAnnotation` | `axvspan` / `axhspan` |
| `point` | `Points` | `scatter` | `scatter` or `Line2D` |
| `segment` | `Segments` | `segment` | `Line2D` |
| `arrow` | Backend hook | `Arrow` | `FancyArrowPatch` |
| `rectangle` | `Rectangles` | `BoxAnnotation` or `quad` | `Rectangle` |
| `ellipse` | `Ellipse` / `Polygons` | Ellipse glyph or polygon | `Ellipse` or polygon |
| `polygon` | `Polygons` | `patch` / `PolyAnnotation` | `Polygon` |
| `polyline` | `Path` | `line` | `Line2D` |
| `text` / labels | `Text` / `Labels` or hook | `Label` | `annotate` |

HoloViews' plot hooks allow access to the underlying Bokeh figure. A hook is a promising first integration because it can add annotations after the normal HoloViews range and rasterization logic. A plain HoloViews overlay is also possible, but adding elements may change ranges or be included in rasterization operations unless handled carefully. Panel can display the resulting HoloViews/Bokeh object through its normal integration.

### Bokeh and HoloViews implementation notes

- Resolve x/y names and any datetime or timedelta display conversion from the actual plot configuration, not from assumptions about `kdims`/`vdims` alone.
- If glyphs affect `DataRange1d`, restrict range computation to scientific renderers or otherwise explicitly exclude annotation glyphs. Do not disable normal data autoscaling as a shortcut.
- Use frame-relative anchors (or supported callbacks for older Bokeh versions) for rule and band labels. Verify them on zoom, resize and inversion.
- Preserve geometry order across Bokeh render levels. An annotation level and a glyph level do not automatically interleave in document order; use a consistent layer strategy and test mixed geometries.
- Track owned models per plot and remove/update only those models during dynamic updates. Never remove unrelated overlays.
- Approximate rotated ellipses with sampled data-space vertices when the native glyph rotation does not preserve the intended geometry under axis transformations.

### Matplotlib implementation notes

- Use blended data/axes transforms for full-frame rules, bands and their labels. Ordinary points and shapes use data coordinates.
- Preserve the plot's data limits and autoscale state, including subsequent autoscale calls; restoring only the displayed limits may not be sufficient if artists altered `dataLim`.
- Map CSS pixels to points (see [styles](styles.md)) and use explicit `zorder` for the geometry and label layers.
- Disable mathematical or TeX interpretation for literal labels where appropriate; do not evaluate label strings.
- Test headless rendering with the Agg backend and export to SVG/PDF.

## Suggested adapter API (not implemented)

The eventual API should allow consumers to pass an existing figure plus explicit axis references. For example, `render_annotations(figure, data, x="energy", y="$value")`. It should be possible to update and remove only annotation artists, expose diagnostics for skipped annotations, and leave the core package free of plotting dependencies. See the [roadmap](../development/roadmap.md) for milestones and acceptance tests.
