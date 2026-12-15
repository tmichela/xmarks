# Limitations and FAQ

## Why don't annotations appear with `da.plot()` or hvPlot?

Apply an xmarks adapter after creating the plot. Use `render_annotations()` on a Bokeh figure or Matplotlib axes, or attach `annotation_hook()` as a HoloViews plot hook. See the [rendering tutorial](tutorials/rendering.md).

## Is this a standard NetCDF or NeXus convention?

No. It is a small documented format using standard JSON and JSON Schema, carried as a regular NetCDF attribute. Other applications can consume the schema and implement the rendering contract.

## Does `annotate(da)` return a new array?

No. It returns an `Annotator` that edits the target attributes in place. Builder methods return the same builder, enabling chaining. Return the original DataArray from your analysis function. Use an xarray copy first if you need independent metadata.

## Why not `vline` and `hline`?

A `rule` references a coordinate, not a particular graphical axis. `rule("energy", 9.5)` is vertical if energy is on x and horizontal if energy is on y. `band` follows the same convention.

## Can I annotate a Dataset?

Yes, select an existing data variable via `variable=`. V1 does not define annotations spanning several variables, or global Dataset annotations. `$value` refers to that variable only.

## Why is my coordinate rejected?

Check its exact name and dtype. An axis can use an implicit dimension index. Selectors and tracks require explicit coordinates. String/categorical, boolean, complex and object-valued coordinates are unsupported. Use `get_annotations(obj, validate_coords=True)` to diagnose stale coordinate references. See [coordinates](reference/coordinates.md).

## Why is my duration annotation in the wrong place?

Raw numeric duration values represent seconds, not the dtype resolution. Pass `np.timedelta64(5, "ns")` to store five nanoseconds as `5e-9` seconds. Use an [axis binding](reference/rendering.md#displayed-axes) when the plot uses a different duration scale.

## How do I show a mark on just one frame?

Write `annotate(cube).rule("x", 10, sel={"time": 20})` on the full array and pass `cube.sel(time=20)` to the renderer. Omit `sel` for a rule shared by every frame. For a position that changes on most frames, use a [track](tutorials/images.md#image-stacks).

## What happens when I rename coordinates or convert units?

Xarray may retain or drop attributes. Update retained references, selector labels and geometry explicitly when their meaning changes. Validation catches missing coordinates and incompatible dtypes. Numeric unit changes may go undetected.

## Can I use an annotation as an analysis mask?

Not directly. An ellipse or polygon is a geometry description, not a computed mask. Store actual scientific masks, fit results and large contours as variables. The polygon validator has quadratic worst-case complexity in the number of vertices; the metadata layer is intended for small shapes.

## Why is an annotation outside the data extent accepted?

Reference values often lie beyond sampled points. Geometry is validated independently of the data extent. The adapters preserve the scientific plot's data ranges, so pan, zoom, or set the plot limits to see annotations outside the current view.

## Can I recover from invalid JSON or a stale coordinate?

Read valid-but-stale metadata with `get_annotations(obj)` (coordinate checking defaults to off), edit the detached document and use `set_annotations`. If the stored document itself is invalid, replace it with a valid document using `set_annotations` or remove it using `clear_annotations`. The builder will not silently discard malformed metadata.

## Is this safe for lazy arrays or concurrent writers?

Coordinate validation only inspects metadata. Resolving a frame reads scalar coordinates used by selectors and tracks. A failed validation leaves the previous attribute intact. Concurrent modifications to the same object's attributes or file are not synchronized.

## Can I use any color or arbitrary HTML labels?

Colors are six-digit hex RGB strings and opacity is separate. Labels are literal plain text. The schema deliberately excludes arbitrary backend-specific styles and executable markup.
