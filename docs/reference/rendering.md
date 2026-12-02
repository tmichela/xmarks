# Rendering annotations

Use the Bokeh or Matplotlib adapter to add annotations to an existing scientific plot. For HoloViews, attach a hook to the final plot, including after rasterization or datashading.

## Installation

The metadata API and `xmarks.renderers.AxisBinding` are available with the base installation. Install the extra for your plotting backend.

| Integration | Install | Supported dependency |
| --- | --- | --- |
| Bokeh | `python -m pip install 'xmarks[bokeh]'` | Bokeh ≥3.9.2, <3.11 |
| Matplotlib | `python -m pip install 'xmarks[matplotlib]'` | Matplotlib ≥3.10, <4 |
| HoloViews | `python -m pip install 'xmarks[holoviews]'` | HoloViews ≥1.23.1, <1.24 with the supported Bokeh versions |

Install the Matplotlib extra alongside the HoloViews extra to use the hook with HoloViews' Matplotlib backend. The [rendering tutorial](../tutorials/rendering.md) uses hvPlot to build HoloViews plots and Datashader for rasterization.

## Bokeh and Matplotlib

Import `render_annotations(plot, obj, *, variable=None, x=None, y=None)` from `xmarks.renderers.bokeh` or `xmarks.renderers.matplotlib`. Pass a Bokeh figure or a Matplotlib `Axes`, respectively. Pass the annotated DataArray as `obj`, or pass a Dataset with `variable="name"` to select an annotated data variable.

Both adapters return an `AnnotationLayer`. Keep the handle to control the layer independently of the scientific plot. Import `AnnotationLayer` and `SkippedAnnotation` from `xmarks.renderers` for type annotations.

Bokeh supports Canvas, SVG, and WebGL figures. Annotation lines and markers use Bokeh's vector drawing paths even when scientific glyphs use WebGL. In notebooks, import `xmarks.renderers.bokeh` before initializing Bokeh or Panel notebook resources so their loader includes the bundled glyph models.

| Member | Behavior |
| --- | --- |
| `layer.update(new_obj)` | Rebuilds the layer from new metadata while retaining the explicit axis bindings, Dataset variable selection and visibility. Invalid metadata raises and leaves the previous layer attached. |
| `layer.set_visible(False)` / `layer.set_visible(True)` | Hides or shows the owned geometry and labels. |
| `layer.remove()` | Detaches the owned geometry and labels. Repeated removal is safe. |
| `layer.skipped` | Diagnostics for annotations that could not be displayed. Each entry has a zero-based document `index`, annotation `type`, optional `id` and `reason`. |

## Displayed axes

The adapters use explicit `x` and `y` bindings first, followed by reliable dimension names from a plotting integration. The defaults for a one-dimensional variable are its dimension on x and `$value` on y. For a two-dimensional variable, the last dimension goes on x and the first goes on y. If a single explicit binding uses the other axis's default reference, the remaining default reference moves to the other axis. Supply explicit references for custom layouts or when there is no unambiguous default. Axis titles and sampled values play no part in choosing a mapping.

Each binding can be a coordinate name, `"$value"` for the variable's measured values, or `AxisBinding(reference, convert=None)` from `xmarks.renderers`. Use a converter when your scientific plot transforms the source coordinates. It receives ordinary numbers for numeric coordinates and implicit indices, seconds for durations, and UTC NumPy datetime scalars for datetime coordinates. Return a finite number in the plotted units or a datetime scalar.

Native Bokeh datetime coordinates use milliseconds from the Unix epoch. Matplotlib uses the datetime converter already installed on the axis. Plot your datetime data before attaching annotations. The default duration units are milliseconds in Bokeh and the xarray coordinate's dtype ticks in Matplotlib. When you plot durations as numbers in another unit, use an explicit converter. For example, use `AxisBinding("delay", convert=lambda seconds: seconds * 1e9)` when the plotted numbers are nanoseconds. See the [delay example](../tutorials/spectra.md#relative-delays) and [coordinate semantics](coordinates.md).

## HoloViews and Panel

Import `annotation_hook(obj, *, variable=None, x=None, y=None, source_for_frame=None)` from `xmarks.renderers.holoviews`. Attach it with `.opts(hooks=[annotation_hook(obj)])` on the final HoloViews plot. It uses the plotted dimensions and effective axis orientation, then delegates to the live Bokeh or Matplotlib adapter. Panel can display the resulting HoloViews plot through its normal pane.

Supply `source_for_frame(plot, element)` when the caller should choose the annotation source. The hook calls it for every rendered frame, even when the element has linked xarray data. Return the annotated DataArray or Dataset to use for that frame, or return `None` to clear the layer. Without a callback, the hook uses the linked xarray source when available and falls back to the original object. Use the hook with a stable Cartesian plot target, including a dynamic plot whose frames replace the data in that target.

## Drawing behavior

- Annotations follow zoom, pan and axis reversal. Rules and bands span the visible frame along their unrestricted axis.
- Data ranges come from scientific plot data, including on subsequent autoscale calls. Annotation geometry and labels are drawn separately from rasterized scientific data.
- Geometry follows document order, with later geometry drawn on top. Labels are drawn above geometry. See [styles and labels](styles.md) for CSS pixel units, label anchors and offsets.
- A valid annotation with a missing axis, incompatible coordinate or failing conversion is skipped and reported. Malformed metadata and unsupported versions raise a validation error. In v1, a mark is eligible for every compatible slice of its owner.
- On log axes, an annotation with geometry outside the positive domain is skipped. Segments between transformed vertices are straight chords in display space. Ellipses are sampled in the original scientific coordinate plane before the adapter swaps axes or applies conversions.
